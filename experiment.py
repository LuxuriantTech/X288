"""Matched single-stream inference on repeated, frozen and published short prompts."""

import argparse
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns
from bench import digest, clock
from device import GPU
from engine import Engine, require
from generate import chat_ids
from meter import Meter
from model import qwen
from native import Libraries
from study import ROOT, make_route, timing_ids
from wide import Program

SEEDS = (10101, 10102, 10103)
SHORT = "Explain in two sentences why the sky is blue."


def sample(run):
    result = run()
    ids = result.pop("ids")[0]
    return ids, dict(ids_sha256=digest(ids), **result)


def control(op, p, count):
    g = op.gpu
    a = perf_counter_ns()
    op.start(p)
    g.sync()
    b = perf_counter_ns()
    op.advance(count - 1)
    g.sync()
    c = perf_counter_ns()
    state = op.engine.state()
    require(state[0] == len(p) + count - 1, "Invalid cursor")
    ids = state[16 + len(p) : 16 + len(p) + count].tolist()
    d = perf_counter_ns()
    return dict(
        ids=[ids],
        prefill_us=(b - a) / 1e3,
        decode_us=(c - b) / 1e3,
        wall_us=(d - a) / 1e3,
        trace=[],
    )


def energy(fn, meter, ids, count=12):
    fn()
    t = meter.temperature()
    start = meter.mj()
    a = perf_counter_ns()
    for _ in range(count):
        result = fn()
        require(result["ids"][0] == ids, "Energy stream changed")
    seconds = (perf_counter_ns() - a) / 1e9
    stop = meter.mj()
    require(stop > start, "Energy counter unavailable")
    return dict(
        start_mj=start,
        stop_mj=stop,
        seconds=seconds,
        requests=count,
        first_c=t,
        last_c=meter.temperature(),
        ids_sha256=digest(ids),
    )


def evaluate(e, inputs, count, rounds, rng, meter=None):
    n = len(next(iter(inputs.values())))
    require(all(len(p) == n for p in inputs.values()), "Prefix lengths differ")
    out = {}
    with ExitStack() as stack:

        def make(name):
            r = make_route(name, n)
            return replace(r, splits=4) if n < r.splits else r

        w12 = stack.enter_context(Program(e, make("w12kv8"), n, (2, 4, 8)))
        if n >= 128:
            w4 = stack.enter_context(Program(e, make("w4kv6"), n, (2, 4, 8)))
        else:
            c = replace(make("w4kv6"), kv="cudnn")
            w4 = stack.enter_context(e.prepare(c, next(iter(inputs.values()))))
        names = list(inputs)
        rng.shuffle(names)
        for name in names:
            p = inputs[name]
            tasks = {
                "w12": lambda: w12.execute([p], count, 1),
                "v1": lambda: w12.execute([p], count, "auto"),
            }
            if n >= 128:
                tasks["w4"] = lambda: w4.execute([p], count, 1)
                tasks["w4reuse"] = lambda: w4.execute([p], count, "auto")
            else:
                tasks["w4"] = lambda: control(w4, p, count)
            row = out[name] = dict(
                prefix=p, length=n, count=count, rounds=rounds, paths={}, order=[]
            )
            methods = list(tasks)
            rng.shuffle(methods)
            for m in methods:
                ids, x = sample(tasks[m])
                row["paths"][m] = dict(ids=ids, trace=x["trace"], samples=[])
            for m, source in (("v1", "w12"), ("w4reuse", "w4")):
                if m in tasks:
                    require(
                        row["paths"][m]["ids"] == row["paths"][source]["ids"],
                        "Greedy mismatch " + m,
                    )
            for _ in range(rounds):
                rng.shuffle(methods)
                row["order"].append(methods[:])
                for m in methods:
                    ids, x = sample(tasks[m])
                    slot = row["paths"][m]
                    require(
                        slot["ids"] == ids and x.pop("trace") == slot["trace"], "Unstable replay"
                    )
                    require(
                        x["decode_us"] > 0
                        and x["wall_us"] >= x["decode_us"] + x["prefill_us"] - 0.01,
                        "Timer",
                    )
                    slot["samples"].append(x)
            if meter is not None:
                rng.shuffle(methods)
                for m in methods:
                    slot = row["paths"][m]
                    slot["energy"] = energy(tasks[m], meter, slot["ids"])
            print(
                name,
                {
                    m: round((count - 1) * 1e6 / median(x["decode_us"] for x in t["samples"]), 1)
                    for m, t in row["paths"].items()
                },
                flush=True,
            )
    return out


def run(w, seed, power):
    rng = Random(seed)
    held = ROOT / "holdout/inputs.json"
    frozen = {k: v["prefix"] for k, v in json.loads(held.read_bytes()).items()}
    short = chat_ids(w.tokenizer, SHORT)
    require(len(short) == 23, "Unexpected benchmark tokens")
    groups = [
        ({f"station_{n}": timing_ids(w.tokenizer, n)}, 65, 3 if n == 16384 else 5)
        for n in (128, 1024, 4096, 16384)
    ]
    groups.extend([(frozen, 32, 3), ({"sky": short}, 128, 5)])
    rng.shuffle(groups)
    with ExitStack() as stack:
        g = stack.enter_context(GPU())
        l = stack.enter_context(Libraries(g))
        meter = stack.enter_context(Meter()) if power else None
        e = Engine(l, w, 16512, (12, 4), storage="fp16", lanes=8)
        out = dict(
            revision=qwen.REVISION,
            device=g.info,
            libraries=l.info,
            start=clock(),
            seed=seed,
            tuning_sha256=sha256((ROOT / "results/tuning.json").read_bytes()).hexdigest(),
            holdout_sha256=sha256(held.read_bytes()).hexdigest(),
            capacity=e.cap,
            arena_bytes=e.allocated,
            driver=meter.driver if meter else None,
            cases={},
        )
        for inputs, count, rounds in groups:
            out["cases"].update(
                evaluate(e, inputs, count, rounds, rng, meter if "station_1024" in inputs else None)
            )
        out["end"] = clock()
        return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, choices=SEEDS, required=True)
    ap.add_argument("--energy", action="store_true")
    args = ap.parse_args()
    w = qwen.load(args.model_dir)
    data = run(w, args.seed, args.energy)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
