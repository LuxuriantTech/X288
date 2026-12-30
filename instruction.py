"""A new within-template test of three demonstrations against the unassisted chat format."""

import argparse
from pathlib import Path
from dataclasses import replace
from collections import defaultdict
from generate import clipped
from backend import encode_chat
from scale import write
from device import GPU
from engine import Engine
from shape import SIZE
from native import Libraries
from study import make_route
from wide import Program
from live import complete
from model.profiles import load
from workloads import instruction_cases

DEMO = [
    (
        "system",
        "Solve the user's problem silently. Output only the final integer. No explanation, punctuation or units.",
    ),
    ("user", "A week has 7 days. How many days in three weeks? Reply with the integer alone."),
    ("assistant", "21"),
    (
        "user",
        "What integer does this Python 3 snippet print? Return that integer alone.\n\nprint(17 - 8)",
    ),
    ("assistant", "9"),
    (
        "user",
        "A rope is 20 metres long. We cut off 8 metres. How many remain? Reply with the integer alone.",
    ),
    ("assistant", "12"),
]


def run(root, out):
    if SIZE not in ("0.6B", "1.7B", "4B"):
        raise ValueError("Use a W12 checkpoint")
    model = load(root)
    groups = defaultdict(list)
    cases = instruction_cases()
    for q in cases:
        for name in ("plain", "examples"):
            prefix = encode_chat(
                model.tokenizer,
                [
                    dict(role=r, content=t)
                    for r, t in (DEMO if name == "examples" else []) + [("user", q["prompt"])]
                ],
            )
            groups[len(prefix)].append((q["id"], name, prefix))
    rows = defaultdict(dict)
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        print(SIZE, e.allocated, len(groups), flush=True)
        for n, batch in sorted(groups.items()):
            r = make_route("w12kv8", n)
            if n < r.splits:
                r = replace(r, splits=4)
            # Scalar only. This experiment evaluates task success, not speed.
            with Program(e, r, n, ()) as g:
                for key, m, prefix in batch:
                    ids = complete(g, prefix, 16, "scalar")["ids"]
                    rows[key][m] = dict(
                        ids=ids,
                        prefix=prefix,
                        text=model.tokenizer.decode(
                            clipped(ids), skip_special_tokens=False
                        ).strip(),
                    )
            e.prefills.pop(n, None)
    write(out, dict(size=SIZE, revision=model.revision, demo=DEMO, rows=rows))
    print(
        {
            m: sum(rows[q["id"]][m]["text"] == q["expected"] for q in cases)
            for m in ["plain", "examples"]
        }
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    run(p.model_dir, p.out)
