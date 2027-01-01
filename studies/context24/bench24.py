"""Matched input-length study with the published X288 v2.3 inference engine."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import subprocess
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SEED = 240131
LENGTHS = (128, 512, 1024, 2048)
CAPACITY = 2320
LIMIT = 48
ROUNDS = 4
ARMS = ("vector", "nova")
INPUT_HASH = "31d15f1338cf98e16331a27f0da40e225bfbc245599bf160b9e94240ed1a075a"


def load_inputs():
    payload = (HERE / "results/inputs.json").read_bytes()
    if sha256(payload).hexdigest() != INPUT_HASH:
        raise ValueError("The study inputs have changed")
    return json.loads(payload)


def schedule(cases):
    """Latin square for lengths. Pair order is ABBA or BAAB at each length."""
    families = sorted({c["family"] for c in cases})
    keys = {(c["target"], c["family"]): c["id"] for c in cases}
    if len(families) != 16 or len(keys) != 64 or len(cases) != 64:
        raise ValueError("Expected 16 families, four lengths")
    for r in range(ROUNDS):
        shuffled = families.copy()
        random.Random(SEED + r).shuffle(shuffled)
        # A balanced square gives each length one visit in each time slot.
        for offset in (0, 1, 3, 2):
            col = (r + offset) % 4
            n = LENGTHS[col]
            arms = ARMS[::-1] if (r in (1, 2)) ^ bool(col % 2) else ARMS
            for arm in arms:
                yield n, r, arm, [keys[n, f] for f in shuffled]


def competing_task(name):
    """Optional Windows process-presence check. Store only a boolean."""
    if not name:
        return False
    if os.name != "nt" or any(c in name for c in '*?/"\\'):
        raise ValueError("Expected a single Windows executable name")
    completed = subprocess.run(
        ["tasklist.exe", "/fi", "imagename eq " + name, "/fo", "csv", "/nh"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=True,
        timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return any(
        s.lower().startswith(b'"' + name.lower().encode("ascii") + b'"')
        for s in completed.stdout.splitlines()
    )


def check_tokens(tokenizer, source):
    from generate import chat_ids
    from contexts import build

    material = build(tokenizer)
    cases = [{k: v for k, v in row.items() if k != "prefix"} for row in material]
    prefixes = {row["id"]: row["prefix"] for row in material}
    if cases != source["cases"] or prefixes != source["prefixes"]:
        raise ValueError("Reconstructed input differs from published corpus")
    for row in cases:
        ids = prefixes[row["id"]]
        if len(ids) != row["target"] or ids != chat_ids(tokenizer, row["prompt"]):
            raise ValueError("Prompt length or template mismatch")
    return len(cases)


def collect(model, e, graphs, cached, out, monitor=None):
    from campaign23 import TABLE
    from draft23 import gpu_table
    from live import complete
    from meter import Meter
    from scale import write
    from shape import SIZE
    from wide import draft_table
    from campaign22 import TABLE as LEGACY

    source = load_inputs()
    if (
        SIZE != "8B"
        or e.cap != CAPACITY
        or sha256(gpu_table()).hexdigest() != TABLE
        or sha256(draft_table().tobytes()).hexdigest() != LEGACY
    ):
        raise ValueError("Check weights, capacity and proposal tables")
    print("Verified", check_tokens(model.tokenizer, source), "tokenized prompts", flush=True)
    prefixes = source["prefixes"]
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".partial")

    def one(key, method, limit=LIMIT):
        prefix = prefixes[key]
        bank = "base" if method == "scalar" else method
        return complete(graphs[len(prefix), bank], prefix, limit, method)

    with Meter() as meter:
        raw = dict(
            model=SIZE,
            bits=4,
            capacity=CAPACITY,
            limit=LIMIT,
            seed=SEED,
            device=e.gpu.info["device"],
            driver=meter.driver,
            revision=model.revision,
            engine_bytes=e.allocated,
            weight_bytes=e.weights[4].nbytes,
            cache_bytes=cached,
            cache_matrices=len(e.prefill_weights),
            table_sha256=TABLE,
            prior_sha256=LEGACY,
            inputs_sha256=INPUT_HASH,
            game_monitor=bool(monitor),
            cases=source["cases"],
            prefixes=prefixes,
            scalar={},
            windows=[],
        )
        # Give all methods a steady resident runtime and exercise every graph shape.
        for n in LENGTHS:
            key = next(k for k, v in prefixes.items() if len(v) == n)
            for name in ("scalar", *ARMS):
                one(key, name, 12)
        print("Warmup complete", flush=True)
        for i, k in enumerate(sorted(prefixes)):
            raw["scalar"][k] = one(k, "scalar")
            if (i + 1) % 16 == 0:
                print("Scalar", i + 1, flush=True)
        write(partial, raw)
        for n, r, method, order in schedule(source["cases"]):
            shared = competing_task(monitor)
            start_temp = meter.temperature()
            before = meter.mj()
            now = perf_counter_ns()
            responses = [one(key, method) for key in order]
            ns = perf_counter_ns() - now
            after = meter.mj()
            end_temp = meter.temperature()
            ending = competing_task(monitor)
            if before >= after:
                raise RuntimeError("Board counter did not advance")
            row = dict(
                target=n,
                round=r,
                method=method,
                order=order,
                start_mj=before,
                end_mj=after,
                wall_ns=ns,
                game_running=shared or ending,
                game_start=shared,
                game_end=ending,
                temperatures_c=[start_temp, end_temp],
                responses=responses,
            )
            raw["windows"].append(row)
            write(partial, raw)
            for key, trial in zip(order, responses, strict=True):
                if trial["ids"] != raw["scalar"][key]["ids"]:
                    raise ArithmeticError(f"Different greedy IDs for {key} {method}, round {r}")
            print(
                r,
                n,
                method,
                f"{ns / 1e9:.2f}s",
                (after - before) / 1000,
                "J",
                start_temp,
                end_temp,
                "shared" if row["game_running"] else "no monitored process",
                flush=True,
            )
        write(out, raw)
        partial.unlink(missing_ok=True)
        print("Complete", len(raw["windows"]), "windows", flush=True)
        import source24

        source24.collect(model, graphs, raw, meter, out.with_name("source.json"), monitor)


def run(args):
    from device import GPU
    from native import Libraries
    from model.profiles import load
    from engine import Engine
    from cache23 import prepare, serving_route
    from wide import DecodeBank, Program
    from shape import SIZE

    if SIZE != "8B":
        raise ValueError("Set X288_SIZE=8B")
    model = load(args.model_dir)
    with GPU() as gpu, Libraries(gpu) as lib, ExitStack() as stack:
        e = Engine(lib, model, CAPACITY, (4,), "k16v8", lanes=8)
        cached = prepare(e, 4)
        banks = {m: stack.enter_context(DecodeBank(e, variant=m)) for m in ("base", *ARMS)}
        graphs = {
            (n, m): stack.enter_context(
                Program(e, serving_route(SIZE, n, m), n, (2, 4, 8), bank=banks[m])
            )
            for n in LENGTHS
            for m in banks
        }
        collect(model, e, graphs, cached, args.out, args.monitor)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--monitor", help="Optional Windows process name to sample at each boundary")
    run(p.parse_args())
