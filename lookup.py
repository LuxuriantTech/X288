"""Small independent task check. Require an exact label, including no extra prose."""

import argparse
from pathlib import Path
import json
from random import Random
from engine import Engine
from generate import chat_ids, clipped
from model import qwen
from native import Libraries
from study import make_route
from wide import Program

SPECS = {
    "v1": ("w12kv8", "auto"),
    "w12": ("w12kv8", 1),
    "w4reuse": ("w4kv6", "auto"),
    "w4": ("w4kv6", 1),
}
from device import GPU


def fixtures():
    random = Random(9192)
    fixtures = []
    for count in (12, 64):
        for j in range(8):
            ids = random.sample(range(100, 999), count)
            labels = list("ABCDEFGH") * (count // 8 + 1)
            random.shuffle(labels)
            where = round((count - 1) * j / 7)
            rows = "\n".join(f"Crate {n} is in section {lab}." for n, lab in zip(ids, labels))
            question = (
                "Read the storage list. Each crate has exactly one assigned section. "
                "Return the single uppercase letter of the section for the requested crate. "
                "Give only that letter without punctuation or explanation.\n\n"
                + rows
                + f"\n\nWhich section contains crate {ids[where]}? Answer with one letter."
            )
            fixtures.append(
                dict(records=count, index=where, question=question, expected=labels[where])
            )
    return fixtures


def run(model):
    items = fixtures()
    for c in items:
        c["ids"] = chat_ids(model.tokenizer, c["question"])
        c["responses"] = {}
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 1024, (12, 4), lanes=8)
        for n in sorted(set(len(c["ids"]) for c in items)):
            cases = [c for c in items if len(c["ids"]) == n]
            for name in SPECS:
                route, mode = SPECS[name]
                with Program(
                    e, make_route(route, n), n, (2, 4, 8) if mode == "auto" else ()
                ) as req:
                    for case in cases:
                        ids = req.execute([case["ids"]], 8, mode)["ids"][0]
                        answer = model.tokenizer.decode(
                            clipped(ids), skip_special_tokens=False
                        ).strip()
                        case["responses"][name] = dict(
                            output=answer, ids=ids, correct=answer == case["expected"]
                        )
        return dict(device=gpu.info, revision=qwen.REVISION, cases=items)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = run(qwen.load(args.model_dir))
    print(
        {name: sum(row["responses"][name]["correct"] for row in result["cases"]) for name in SPECS}
    )
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
