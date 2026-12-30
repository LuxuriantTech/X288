"""Paired warm trials on W12 and W4. The device counter covers the full generated request stream."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import random
from time import perf_counter_ns

import holdout23
from cache23 import profile, prepare, serving_route

FROZEN = "3539393be52b1ceb98b4858bcb53a1ebf9d9aa73a4933e69e332b8a48b3d41c2"
TABLE = "468eda09027950332469a3fbdb1152d801df878470dfb129c68434091f27210c"
SEED = 230053
LIMIT = 48
CAPACITY = 512
ARMS = ("v1", "draft", "vector", "nova")


def study(size):
    questions = holdout23.cases()
    if sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest() != FROZEN:
        raise ValueError("Unexpected workload")
    if size == "0.6B":
        return questions, ARMS
    # Half of each category for the 8B run, one quarter for the transfer checks.
    fraction = {"8B": 2, "1.7B": 4, "4B": 4}[size]
    selected = [
        q
        for q in questions
        if int(q["id"].split("-")[-1]) <= (64 if q["category"] == "Math" else 32) // fraction
    ]
    return selected, ("draft", "vector", "nova") if size == "8B" else ("vector", "nova")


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
    from study import ROOT
    from wide import Program, DecodeBank
    from draft23 import gpu_table
    import coach22
    from backend import encode_chat
    from generate import clipped

    questions, methods = study(SIZE)
    if sha256(gpu_table()).hexdigest() != TABLE:
        raise ValueError("Unexpected prior")
    print(SIZE, "verifying checkpoint", flush=True)
    model = load(root)
    print(SIZE, "checkpoint verified", flush=True)
    prefixes = {q["id"]: chat_ids(model.tokenizer, q["prompt"]) for q in questions}
    historical = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter, ExitStack() as stack:
        e = Engine(lib, model, CAPACITY, (profile(SIZE),), "k16v8", lanes=8)
        cached = prepare(e, profile(SIZE))
        print(SIZE, "resident", e.allocated, "cache", cached, flush=True)
        variants = ("base",) + tuple(m for m in methods if m != "v1")
        banks = {v: stack.enter_context(DecodeBank(e, variant=v)) for v in variants}
        variants_for = {k: k if k in variants else "base" for k in ("scalar", *methods)}
        graphs = {}
        sizes = set(map(len, prefixes.values())) | {256}
        for n in sorted(sizes):
            for name in variants:
                r = serving_route(SIZE, n, name)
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
            for name in ("base", "vector", "nova"):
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
            if len(set(digests)) != 1:
                raise ArithmeticError(f"Different first-row logits at width {width}")
            arithmetic.append(
                dict(width=width, base=digests[0], vector=digests[1], nova=digests[2])
            )

        print(SIZE, "logits agree", flush=True)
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
            bits=profile(SIZE),
            weight_bytes=e.weights[profile(SIZE)].nbytes,
            engine_bytes=e.allocated,
            cache_bytes=cached,
            cache_matrices=len(e.prefill_weights),
            math={},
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
        write(out.with_suffix(".partial"), raw)
        # Untimed, after the last energy window. Use the same frozen coach on all sizes.
        for q in questions:
            if q["category"] != "Math":
                continue
            key = q["id"]
            prefix = encode_chat(model.tokenizer, coach22.messages(q["prompt"]))
            n = len(prefix)
            for name in ("base", "nova"):
                if (n, name) not in graphs:
                    graphs[n, name] = stack.enter_context(
                        Program(e, serving_route(SIZE, n, name), n, (2, 4, 8), bank=banks[name])
                    )
            assisted = one(prefix, "nova")
            control = one(prefix, "scalar")
            if assisted["ids"] != control["ids"]:
                raise ArithmeticError(f"Assisted mismatch on {key}")

            def decode(ids):
                return model.tokenizer.decode(clipped(ids), skip_special_tokens=True)

            raw["math"][key] = dict(
                prefix=prefix,
                assisted=assisted,
                scalar=control,
                raw_text=decode(reference[key]["ids"]),
                assisted_text=decode(assisted["ids"]),
            )
        write(out, raw)
        out.with_suffix(".partial").unlink(missing_ok=True)
        print(SIZE, "saved", len(raw["math"]), "assisted replies", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.model_dir, a.out)
