"""Paired, stop-aware W12 speed trials on the frozen 2.1 questions."""

import argparse
from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import random
from time import perf_counter_ns

from challenges import cases

METHODS = ("v1", "live", "adaptive", "bank")
ORDER_SEED = 21037
LIMIT = 48
PASSES = 3
WIDTHS = (2, 4, 8)
SET_SHA = "499dfb2c707ad9d18e44ffbc2ee17488d1dc9d9b8eeeaec1589453bb2a6b528c"


def sequence(n, index):
    # Rotate a fresh per-query permutation on repeat visits.
    order = list(METHODS)
    random.Random(ORDER_SEED + n).shuffle(order)
    return order[index:] + order[:index]


def run(root, out):
    from device import GPU
    from engine import Engine
    from generate import chat_ids
    from live import complete
    from meter import Meter
    from model.profiles import load
    from native import Libraries
    from scale import write
    from shape import SIZE
    from study import make_route, ROOT
    from wide import Program, DecodeBank

    samples = cases()
    if (
        SIZE != "0.6B"
        or sha256(json.dumps(samples, sort_keys=True).encode()).hexdigest() != SET_SHA
    ):
        raise ValueError("Unexpected checkpoint or workload")
    model = load(root)
    groups = defaultdict(list)
    for index, q in enumerate(samples):
        prefix = chat_ids(model.tokenizer, q["prompt"])
        groups[len(prefix)].append((index, q["id"], prefix))
    sizes = sorted(groups)
    random.Random(ORDER_SEED).shuffle(sizes)
    fixed = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    raw = dict(
        model=SIZE,
        revision=model.revision,
        cases_sha256=SET_SHA,
        max_tokens=LIMIT,
        rounds=PASSES,
        seed=ORDER_SEED,
        rows={},
        setup=[],
        energy=[],
    )
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter:
        raw.update(device=gpu.info["device"], driver=meter.driver)
        e = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        with DecodeBank(e) as bank:
            # Warm the CUDA runtime, but start the changing-length trial with an empty bank.
            with Program(e, make_route("w12kv8", 256), 256, WIDTHS) as warmup:
                complete(warmup, next(iter(fixed.values()))["prefix"], 16, "v1")
            e.prefills.pop(256, None)
            for position, n in enumerate(sizes):
                route = make_route("w12kv8", n)
                if n < route.splits:
                    route = replace(route, splits=4)
                key = groups[n][0][1]
                prefix = groups[n][0][2]
                # Drop the prefill plan between arms. Alternate who pays for first use of n.
                arms = ["v1", "bank"]
                if position % 2:
                    arms.reverse()
                cold = dict(id=key, n=n, order=arms)
                for name in arms:
                    start = perf_counter_ns()
                    with Program(
                        e, route, n, WIDTHS, bank=bank if name == "bank" else None
                    ) as graph:
                        made = perf_counter_ns()
                        initial = complete(
                            graph, prefix, LIMIT, "adaptive" if name == "bank" else "v1"
                        )
                        end = perf_counter_ns()
                    cold[name] = dict(
                        setup_us=(made - start) / 1e3,
                        total_us=(end - start) / 1e3,
                        ids=initial["ids"],
                    )
                    e.prefills.pop(n, None)
                raw["setup"].append(cold)
                with (
                    Program(e, route, n, WIDTHS) as base,
                    Program(e, route, n, WIDTHS, bank=bank) as shared,
                ):
                    for graph in (base, shared):
                        graph.execute([prefix], 8, 1)
                        for width in WIDTHS:
                            graph.execute([prefix], 2, width)
                    for index, key, prefix in groups[n]:
                        baseline = complete(base, prefix, LIMIT, "scalar")
                        row = dict(prefix=prefix, scalar=baseline, passes=[])
                        for visit in range(PASSES):
                            sample = dict(order=sequence(index, visit))
                            for name in sample["order"]:
                                fast = name == "bank"
                                trial = complete(
                                    shared if fast else base,
                                    prefix,
                                    LIMIT,
                                    "adaptive" if fast else name,
                                )
                                if trial["ids"] != baseline["ids"]:
                                    raise ArithmeticError(
                                        f"Different tokens on {key} {name} pass {visit}"
                                    )
                                sample[name] = trial
                            row["passes"].append(sample)
                        raw["rows"][key] = row
                e.prefills.pop(n, None)
                print("length", n, "requests", len(raw["rows"]), flush=True)
            # Energy uses the same fixed twelve passages as v2.0 and three rotated windows.
            route = make_route("w12kv8", 256)
            with (
                Program(e, route, 256, WIDTHS) as base,
                Program(e, route, 256, WIDTHS, bank=bank) as shared,
            ):
                names = ("v1", "live", "bank")

                def window(method):
                    fast = method == "bank"
                    return [
                        complete(
                            shared if fast else base,
                            row["prefix"],
                            32,
                            "adaptive" if fast else method,
                        )["ids"]
                        for row in fixed.values()
                    ]

                reference = window("v1")
                for name in names:
                    if window(name) != reference:
                        raise ArithmeticError("Energy warmup disagreement")
                for i in range(3):
                    for name in names[i:] + names[:i]:
                        first = meter.mj()
                        start = perf_counter_ns()
                        result = window(name)
                        elapsed = (perf_counter_ns() - start) / 1e9
                        last = meter.mj()
                        if last <= first or result != reference:
                            raise ArithmeticError("Invalid energy window")
                        raw["energy"].append(
                            dict(
                                method=name,
                                round=i,
                                tokens=sum(map(len, result)),
                                start_mj=first,
                                end_mj=last,
                                seconds=elapsed,
                                ids=result,
                            )
                        )
    write(out, raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.model_dir, args.out)
