"""Check the frozen tokenizer hash, speed inputs, math inputs, and saved math replies."""

import argparse
from hashlib import sha256
from pathlib import Path
from tokenizers import Tokenizer
from audit import valid, read
from audit22 import SIZES, check_integrated
import arith22
from backend import encode_chat
from campaign22 import study, TABLE
from generate import chat_ids, clipped
from tokens21 import TOKENIZER
from wide import draft_table


def verify(path):
    valid(sha256(path.read_bytes()).hexdigest() == TOKENIZER, "Wrong tokenizer")
    valid(sha256(draft_table().tobytes()).hexdigest() == TABLE, "Uploaded prior contents")
    tok = Tokenizer.from_file(str(path))
    for size in SIZES:
        chat = read(f"results/traffic22-{size}.json")
        math = read(f"results/arith22-{size}.json")
        cross = read(f"results/vector22-{size}.json")
        for q in study(size)[0]:
            valid(chat_ids(tok, q["prompt"]) == chat["prefixes"][q["id"]], "Unexpected chat input")
        for key, mode, request in arith22.prompts():
            sample = math["rows"][key][mode]
            valid(encode_chat(tok, request) == sample["prefix"], "Unexpected calculator input")
            text = tok.decode(clipped(sample["ids"]), skip_special_tokens=True)
            valid(sample["text"] == text, "Unexpected expression")
        total = check_integrated(cross, math)
        print(
            size,
            len(chat["prefixes"]),
            "chat inputs,",
            len(math["rows"]) * 2,
            "calculations,",
            total,
            "integrated matches",
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tokenizer", type=Path)
    verify(p.parse_args().tokenizer)
