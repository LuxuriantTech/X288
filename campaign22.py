"""Paired warm W12 trials. The device counter covers the full generated request stream."""

import argparse
from contextlib import ExitStack
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import random
from time import perf_counter_ns

import holdout22

FROZEN = "0a9c1a196dd0a4f96782740cb399e4e631fa0b8e34e8e56fc1f4dee420d1fa40"
TABLE = "cdd43b4de16a67a63f12159f81585ac085dc089843399212c39ca281c739b884"
SEED = 220052
LIMIT = 48
CAPACITY = 512
ARMS = ("v1", "adaptive", "width", "prior", "vector")
TRANSFER = ("v1", "vector")


def study(size):
    questions = holdout22.cases()
    if sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest() != FROZEN:
        raise ValueError("Unexpected workload")
    if size == "0.6B":
        return questions, ARMS
    if size in ("1.7B", "4B"):
        # Preselected first 16 prompts of each category, kept in original order.
        return [r for r in questions if int(r["id"].split("-")[-1]) <= 16], TRANSFER
    raise ValueError("Use a supported W12 model")


def schedule(size):
    questions, methods = study(size)
    for i in range(len(methods)):
        order = [q["id"] for q in questions]
        random.Random(SEED + i).shuffle(order)
        for method in methods[i:] + methods[:i]:
            yield i, method, order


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
    from wide import Program, DecodeBank, draft_table

    questions, methods = study(SIZE)
    if sha256(draft_table().tobytes()).hexdigest() != TABLE:
        raise ValueError("Unexpected prior")
    model = load(root)
    prefixes = {q["id"]: chat_ids(model.tokenizer, q["prompt"]) for q in questions}
    historical = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter, ExitStack() as stack:
        e = Engine(lib, model, CAPACITY, (12,), "k16v8", lanes=8)
        variants = ("base", "prior", "vector") if SIZE == "0.6B" else ("base", "vector")
        banks = {v: stack.enter_context(DecodeBank(e, variant=v)) for v in variants}
        variants_for = {k: k if k in variants else "base" for k in ("scalar", *methods)}
        graphs = {}
        sizes = set(map(len, prefixes.values())) | {256}
        for n in sorted(sizes):
            r = make_route("w12kv8", n)
            if n < r.splits:
                r = replace(r, splits=4)
            for name in variants:
                graphs[n, name] = stack.enter_context(Program(e, r, n, (2, 4, 8), bank=banks[name]))
        print(SIZE, len(sizes), "shapes", len(graphs), "programs", flush=True)

        def one(prefix, method, limit=LIMIT):
            return complete(graphs[len(prefix), variants_for[method]], prefix, limit, method)

        # Verify the full visible vocabulary logits of the new projections on old data.
        import numpy as np

        arithmetic = []
        hist = next(iter(historical.values()))["prefix"]
        for width in (2, 4, 8):
            digests = []
            for name in ("base", "vector"):
                graph = graphs[256, name]
                graph.begin([hist], 16)
                # With no match, drafts may differ. Compare the first, causal row only.
                graph.graphs[width]()
                row = gpu.read(e.logits, (151936,), np.float32)
                if not np.isfinite(row).all():
                    raise ArithmeticError("Invalid vocabulary output")
                digests.append(sha256(row.tobytes()).hexdigest())
                graph.goal = None
                e.owner = None
            if digests[0] != digests[1]:
                raise ArithmeticError(f"Different first-row logits at width {width}")
            arithmetic.append(dict(width=width, base=digests[0], vector=digests[1]))

        reference = {k: one(v, "scalar") for k, v in prefixes.items()}
        for name in methods:
            for n in sorted(sizes):
                candidate = hist if n == 256 else next(v for v in prefixes.values() if len(v) == n)
                one(candidate, name, 10)
        raw = dict(
            model=SIZE,
            revision=model.revision,
            device=gpu.info["device"],
            driver=meter.driver,
            set_sha256=FROZEN,
            table_sha256=TABLE,
            seed=SEED,
            capacity=CAPACITY,
            limit=LIMIT,
            prefixes=prefixes,
            scalar=reference,
            logits=arithmetic,
            windows=[],
            historical=[],
        )

        def observe(i, method, order, get):
            temp = meter.temperature()
            before = meter.mj()
            t = perf_counter_ns()
            responses = [get(key, method) for key in order]
            elapsed = perf_counter_ns() - t
            after = meter.mj()
            endtemp = meter.temperature()
            if after <= before:
                raise RuntimeError("Counter did not advance")
            return dict(
                round=i,
                method=method,
                order=order,
                start_mj=before,
                end_mj=after,
                wall_ns=elapsed,
                temperatures_c=[temp, endtemp],
                responses=responses,
            )

        for i, method, order in schedule(SIZE):
            sample = observe(i, method, order, lambda key, m: one(prefixes[key], m))
            for key, trial in zip(order, sample["responses"]):
                if trial["ids"] != reference[key]["ids"]:
                    raise ArithmeticError(f"Disagreement on {SIZE} {i} {method} {key}")
            raw["windows"].append(sample)
            if method == (methods[i:] + methods[:i])[-1] and i + 1 < len(methods):
                # Stop safely on interruption with all completed rotations available.
                write(out.with_suffix(".partial"), raw)
            print(
                SIZE,
                i,
                method,
                "wall",
                round(sample["wall_ns"] / 1e9, 2),
                "joules",
                round((sample["end_mj"] - sample["start_mj"]) / 1000, 1),
                flush=True,
            )
        if SIZE == "0.6B":
            # Historical energy comparison with repeated 256-ID prefixes, separate from the new set.
            keys = list(historical) * 8
            target = {k: one(row["prefix"], "scalar", 32)["ids"] for k, row in historical.items()}
            for i, method in enumerate(("v1", "vector", "vector", "v1")):
                sample = observe(
                    i // 2, method, keys, lambda key, m: one(historical[key]["prefix"], m, 32)
                )
                for key, trial in zip(keys, sample["responses"]):
                    if trial["ids"] != target[key]:
                        raise ArithmeticError("Historical output mismatch")
                raw["historical"].append(sample)
            raw["historical_scalar"] = target
        write(out, raw)
        out.with_suffix(".partial").unlink(missing_ok=True)
        if SIZE in ("1.7B", "4B"):
            # Reuse the already loaded weights for a separate, untimed correctness check.
            # This follow-up starts only after saving all performance measurements.
            from cross22 import collect

            stack.close()
            collect(e, model, out.with_name(f"vector22-{SIZE}.json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.model_dir, a.out)
