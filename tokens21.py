"""Verify the model-dependent correspondence of 2.1 text and token IDs, without weights."""

import argparse
from hashlib import sha256
from pathlib import Path
from tokenizers import Tokenizer
from audit import valid, read
from audit21 import SPEED
from backend import encode_chat
from challenges import cases
from generate import chat_ids, clipped
from instruction import DEMO
from math_audit import REVISIONS, PROMPTS
from math_bench import prompts, prompt_hash

TOKENIZER = "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4"


def verify(path):
    valid(sha256(path.read_bytes()).hexdigest() == TOKENIZER, "Tokenizer digest")
    tok = Tokenizer.from_file(str(path))
    chats = list(prompts(DEMO))
    valid(prompt_hash(chats) == PROMPTS, "Prompt source")
    for size in REVISIONS:
        rows = read(f"results/math-{size}.json")["rows"]
        for key, name, chat in chats:
            row = rows[key][name]
            valid(encode_chat(tok, chat) == row["prefix"], f"Input {size} {key} {name}")
            valid(
                tok.decode(clipped(row["ids"]), skip_special_tokens=True) == row["text"],
                f"Output {size} {key} {name}",
            )
        print(size, len(chats), "math prompts and replies")
    speed = read(SPEED)["rows"]
    for row in cases():
        valid(chat_ids(tok, row["prompt"]) == speed[row["id"]]["prefix"], "Speed prefix")
    stream = read("results/serving-2.1.json")["streams"][0]["requests"]
    for row in stream:
        ids = speed[row["id"]]["scalar"]["ids"]
        valid(tok.decode(clipped(ids), skip_special_tokens=True) == row["text"], "Serving reply")
    print(len(speed), "speed prompts and serving responses")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tokenizer", type=Path)
    verify(parser.parse_args().tokenizer)
