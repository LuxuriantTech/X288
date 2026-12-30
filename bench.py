"""Matched single-stream inference runs with all 28 layers on device."""

import argparse
from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
from random import Random
from statistics import median
import time
import numpy as np
from device import GPU
from model import qwen
from native import Libraries
from engine import Engine, require
from study import ROOT, LENGTHS, SEEDS, STEPS, SPECS, ROUNDS, timing_ids, make_route
from meter import Meter


def clock():
    return datetime.now(timezone.utc).isoformat()


def digest(ids):
    return sha256(np.asarray(ids, dtype="<i4").tobytes()).hexdigest()


def one(m, prefix, steps=STEPS):
    e = m.engine
    g = e.gpu
    start = time.perf_counter_ns()
    e.init(prefix)
    e.owner = m
    pre = g.time_us([m.prefill], 1)
    decode = g.time_us([m.decode], steps)
    state = e.state()
    wall = (time.perf_counter_ns() - start) / 1000.0
    require(state[0] == len(prefix) + steps, "Graph cursor")
    seq = state[16 + len(prefix) : 17 + len(prefix) + steps].tolist()
    require(len(seq) == 1 + steps and all(0 <= i < qwen.VOCAB for i in seq), "Bad token stream")
    return dict(prefill_us=pre, decode_us=decode, wall_us=wall, ids_sha256=digest(seq)), seq


def energy_window(m, prefix, meter, count=16):
    e = m.engine
    e.init(prefix)
    e.owner = m

    def enqueue():
        m.prefill()
        for _ in range(STEPS):
            m.decode()

    enqueue()
    e.gpu.sync()
    t0 = meter.temperature()
    a = meter.mj()
    start = time.perf_counter_ns()
    for _ in range(count):
        enqueue()
    e.gpu.sync()
    seconds = (time.perf_counter_ns() - start) / 1e9
    b = meter.mj()
    t1 = meter.temperature()
    state = e.state()
    require(b > a and state[0] == len(prefix) + STEPS, "NVML energy or final cursor")
    return dict(
        requests=count,
        seconds=seconds,
        start_mj=a,
        stop_mj=b,
        start_c=t0,
        end_c=t1,
        ids_sha256=digest(state[16 + len(prefix) : 17 + len(prefix) + STEPS]),
    )


def case(model, n, seed, smoke=False, with_power=False):
    rng = Random(n + seed)
    prefix = timing_ids(model.tokenizer, n)
    cap = n + 128
    methods = list(SPECS)
    rng.shuffle(methods)
    with ExitStack() as stack:
        g = stack.enter_context(GPU())
        l = stack.enter_context(Libraries(g))
        meter = stack.enter_context(Meter()) if with_power else None
        e = Engine(l, model, cap, (0, 1, 4, 12))
        result = dict(
            length=n,
            steps=STEPS,
            capacity=cap,
            device=g.info,
            libraries=l.info,
            driver=meter.driver if meter else None,
            arena_bytes=e.allocated,
            prefix_sha256=digest(prefix),
            routes={},
        )
        req = {}
        for name in methods:
            r = make_route(name, n)
            m = req[name] = stack.enter_context(e.prepare(r, prefix))
            ids = m.generate(prefix, STEPS + 1)
            result["routes"][name] = dict(
                design=asdict(r),
                weights=e.weights[r.packed].nbytes,
                kv=r.cache_bytes(cap),
                ids=ids,
                decode_operations=len(m.decode_ops),
                prefill_operations=len(m.prefill_ops),
                samples=[],
            )
        result["cudnn_plans"] = e.decoder.calibration
        result["prefill_plan"] = e.prefills[n].graph.get_plan_name_at_index(e.prefills[n].index)
        rounds = 1 if smoke else (3 if n >= 16384 else ROUNDS)
        for _ in range(rounds):
            rng.shuffle(methods)
            for name in methods:
                row, ids = one(req[name], prefix)
                item = result["routes"][name]
                require(ids == item["ids"], f"Unstable output for {name} at {n}")
                item["samples"].append(row)
        if meter:
            names = ["dense", "w12kv8", "w8", "w8kv6", "w8kv8", "w4kv6"]
            rng.shuffle(names)
            for name in names:
                item = result["routes"][name]
                row = energy_window(req[name], prefix, meter)
                require(row["ids_sha256"] == digest(item["ids"]), "Energy run changed the output")
                item["energy"] = row
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=SEEDS, required=True)
    parser.add_argument("--smoke", type=int, choices=LENGTHS)
    parser.add_argument(
        "--energy",
        action="store_true",
        help="Sample NVML around 16 complete requests at length 1024",
    )
    args = parser.parse_args()
    model = qwen.load(args.model_dir)
    data = dict(
        revision=qwen.REVISION,
        start=clock(),
        seed=args.seed,
        python=platform.python_version(),
        frontend=version("nvidia-cudnn-frontend"),
        numpy=np.__version__,
        steps=STEPS,
        tuning_sha256=sha256((ROOT / "results/tuning.json").read_bytes()).hexdigest(),
        cases=[],
    )
    lengths = [args.smoke] if args.smoke else list(LENGTHS)
    Random(args.seed).shuffle(lengths)
    for n in lengths:
        print("prefix", n, clock(), flush=True)
        record = case(model, n, args.seed, bool(args.smoke), args.energy and n == 1024)
        print(
            {
                m: round(1e6 / median(s["decode_us"] for s in a["samples"]), 1)
                for m, a in record["routes"].items()
            },
            flush=True,
        )
        data["cases"].append(record)
    data["end"] = clock()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
