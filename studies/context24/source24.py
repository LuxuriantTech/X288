"""Independent check using tagged source excerpts instead of structured records."""

from hashlib import sha256
import json
from pathlib import Path
import random
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
CASES = (
    (
        "wide.py",
        "Explain why the code captures operations. Name one invariant needed for safe reuse.",
    ),
    ("engine.py", "Describe the numerical representation and identify a boundary worth testing."),
    (
        "device.py",
        "Summarize how this wrapper deals with native libraries. Explain a likely failure mode.",
    ),
    ("audit.py", "Review this validation code. What corruption should a negative test introduce?"),
    ("serve.py", "Review this local HTTP implementation and propose one input validation test."),
    ("reuse.cu", "Explain how the parallel work is split and identify one indexing assumption."),
    ("decode.cu", "Summarize how the kernels use memory and name one numerical check to run."),
    ("resident.cu", "Explain the role of the GPU code and propose a test for a shape boundary."),
)
LENGTHS = (128, 2048)
SEED = 240133


def sources():
    for name, prompt in CASES:
        yield (
            name,
            "You are reviewing an excerpt of " + name + ". " + prompt + "\n\nSource excerpt:\n",
            (HERE.parents[1] / name).read_text(encoding="utf-8"),
        )


def build(tok):
    from generate import chat_ids

    cases = []
    prefixes = {}
    for name, intro, text in sources():
        ids = tok.encode(text, add_special_tokens=False).ids
        for n in LENGTHS:
            k = n - len(chat_ids(tok, intro))
            for count in range(k - 5, k + 6):
                snippet = tok.decode(ids[:count], skip_special_tokens=False)
                prefix = chat_ids(tok, intro + snippet)
                if text.startswith(snippet) and len(prefix) == n:
                    break
            else:
                raise ValueError(f"No {n}-token excerpt of {name}")
            key = f"{name}-{n}"
            cases.append(dict(id=key, family=name, target=n, prompt=intro + snippet))
            prefixes[key] = prefix
    return dict(cases=cases, prefixes=prefixes)


def schedule():
    for r in range(2):
        names = [f[0] for f in CASES]
        random.Random(SEED + r).shuffle(names)
        for n in LENGTHS[:: 1 if r == 0 else -1]:
            for method in ("nova", "vector") if bool(r) ^ (n == 2048) else ("vector", "nova"):
                yield n, r, method, [f"{name}-{n}" for name in names]


def collect(model, graphs, raw, meter, path, monitor):
    from bench24 import LIMIT, competing_task
    from scale import write
    from live import complete

    payload = build(model.tokenizer)
    expected = load_inputs()
    if payload != expected:
        raise ValueError("Source excerpt mismatch")
    data = {
        k: raw[k]
        for k in (
            "model",
            "revision",
            "device",
            "driver",
            "bits",
            "capacity",
            "limit",
            "table_sha256",
            "prior_sha256",
            "game_monitor",
            "cache_bytes",
        )
    }
    data.update(**payload, seed=SEED, scalar={}, windows=[])

    def one(key, method):
        prefix = payload["prefixes"][key]
        return complete(
            graphs[len(prefix), "base" if method == "scalar" else method], prefix, LIMIT, method
        )

    data["scalar"] = {k: one(k, "scalar") for k in payload["prefixes"]}
    for target, r, method, order in schedule():
        a = competing_task(monitor)
        t0 = meter.temperature()
        before = meter.mj()
        clock = perf_counter_ns()
        responses = [one(key, method) for key in order]
        ns = perf_counter_ns() - clock
        after = meter.mj()
        t1 = meter.temperature()
        b = competing_task(monitor)
        if after <= before or any(
            x["ids"] != data["scalar"][k]["ids"] for x, k in zip(responses, order, strict=True)
        ):
            raise ValueError("Source study counter or parity failure")
        data["windows"].append(
            dict(
                target=target,
                round=r,
                method=method,
                order=order,
                start_mj=before,
                end_mj=after,
                wall_ns=ns,
                game_start=a,
                game_end=b,
                game_running=a or b,
                temperatures_c=[t0, t1],
                responses=responses,
            )
        )
        write(path.with_suffix(".partial"), data)
        print(
            "Source",
            r,
            target,
            method,
            round(ns / 1e9, 2),
            "seconds",
            after - before,
            "mJ",
            flush=True,
        )
    write(path, data)
    path.with_suffix(".partial").unlink(missing_ok=True)
    import paired24

    paired24.collect(graphs, raw, meter, path.with_name("paired.json"), monitor)


def load_inputs():
    payload = (HERE / "results/source-inputs.json").read_bytes()
    if (
        sha256(payload).hexdigest()
        != "25d36c8f2cad90ff2c94f8b5876cab17fd6f35fc693a7fc4c3436fe3b915f9b6"
    ):
        raise ValueError("Unexpected source input record")
    return json.loads(payload)
