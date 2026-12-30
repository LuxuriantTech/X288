"""Check all tokenized requests, assistant texts and both GPU proposal tables."""

import argparse
from hashlib import sha256
from pathlib import Path
from tokenizers import Tokenizer
from audit import valid, read
from backend import encode_chat
from cache23 import MODELS
import campaign22, campaign23, coach22
from draft23 import gpu_table
from generate import chat_ids, clipped
from tokens21 import TOKENIZER
from wide import draft_table


def verify(path, sizes=MODELS):
    valid(sha256(path.read_bytes()).hexdigest() == TOKENIZER, "Wrong tokenizer")
    valid(sha256(gpu_table()).hexdigest() == campaign23.TABLE, "Draft23 upload")
    valid(sha256(draft_table().tobytes()).hexdigest() == campaign22.TABLE, "Prior upload")
    tok = Tokenizer.from_file(str(path))
    for size in sizes:
        raw = read(f"results/traffic23-{size}.json")
        for q in campaign23.study(size)[0]:
            key = q["id"]
            valid(raw["prefixes"][key] == chat_ids(tok, q["prompt"]), "Chat template mismatch")
            if q["category"] != "Math":
                continue
            row = raw["math"][key]
            valid(
                encode_chat(tok, coach22.messages(q["prompt"])) == row["prefix"], "Coach template"
            )
            for ids, name in (
                (raw["scalar"][key]["ids"], "raw_text"),
                (row["assisted"]["ids"], "assisted_text"),
            ):
                valid(
                    tok.decode(clipped(ids), skip_special_tokens=True) == row[name], "Text mismatch"
                )
        print(
            size,
            len(raw["prefixes"]),
            "ordinary prompts,",
            len(raw["math"]),
            "assisted prompts,",
            len(raw["math"]) * 2,
            "decoded math responses",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tokenizer", type=Path)
    p.add_argument("--size", choices=MODELS)
    args = p.parse_args()
    verify(args.tokenizer, (args.size,) if args.size else MODELS)
