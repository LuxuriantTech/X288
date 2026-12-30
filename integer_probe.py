"""Follow-up to the strict numeric responses. Use the same input IDs and no answer hints."""

import argparse, json
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from constrained import alphabet, restricted
from device import GPU
from engine import Engine
from generate import chat_ids
from model.profiles import load
from native import Libraries
from shape import SIZE
from study import make_route, ROOT
from wide import Program
from scale import write
from workloads import cases


def run(model_dir, out):
    if SIZE != "0.6B":
        raise ValueError("This follow-up uses 0.6B")
    source = json.loads((ROOT / "results/live.json").read_bytes())
    original = {r["id"]: r["prefix"] for r in source["rows"]}
    model = load(model_dir)
    digit_ids = alphabet(model.tokenizer, "0123456789")
    groups = defaultdict(list)
    for row in cases():
        if row["expected"] is not None:
            prefix = chat_ids(model.tokenizer, row["prompt"])
            if prefix != original[row["id"]]:
                raise ValueError("Prompt changed")
            groups[len(prefix)].append((row["id"], prefix))
    results = {}
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        for n, batch in sorted(groups.items()):
            r = make_route("w12kv8", n)
            if n < r.splits:
                r = replace(r, splits=4)
            with Program(e, r, n, ()) as graph:
                for key, prefix in batch:
                    ids = restricted(graph, prefix, digit_ids, 5)
                    results[key] = dict(ids=ids, text=model.tokenizer.decode(ids))
        data = dict(
            device=gpu.info["device"],
            revision=model.revision,
            digits=digit_ids,
            max_chars=5,
            rows=results,
        )
    write(out, data)
    print(
        "numeric follow-up",
        len(results),
        sum(
            results[q["id"]]["text"] == q["expected"] for q in cases() if q["expected"] is not None
        ),
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    run(p.model_dir, p.out)
