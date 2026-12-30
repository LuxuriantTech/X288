"""Force a single initial digit, then let the unconstrained model end the integer."""

import argparse
from pathlib import Path
from dataclasses import replace
from collections import defaultdict
import numpy as np
from model.profiles import load
from model.qwen import VOCAB
from constrained import alphabet, restricted
from generate import chat_ids
from scale import write
from device import GPU
from engine import Engine, require
from shape import SIZE
from native import Libraries
from study import make_route
from wide import Program
from workloads import cases, transfer


def read_number(graph, prefix, digits):
    graph.begin([prefix], 6)
    e = graph.e
    graph.goal = None
    logits = e.gpu.read(e.logits, (VOCAB,), np.float32)
    require(np.isfinite(logits[digits]).all(), "Masked logits")
    first = digits[int(np.argmax(logits[digits]))]
    state = e.state()
    require(state[0] == len(prefix), "Unexpected first position")
    raw = [int(state[3])]
    state[3] = state[16 + state[0]] = first
    e.gpu.write(e.ctl, state)
    answer = [first]
    for _ in range(5):
        graph.graphs[1]()
        head = e.gpu.read(e.ctl, (8,), np.int32)
        require(not head[2] and head[0] == len(prefix) + len(answer), "Invalid digit step")
        token = int(head[3])
        raw.append(token)
        if token not in digits or len(answer) == 5:
            break
        answer.append(token)
    e.owner = None
    return answer, raw


def run(root, out):
    if SIZE == "8B":
        raise ValueError("Use a W12 checkpoint")
    model = load(root)
    digits = alphabet(model.tokenizer, "0123456789")
    groups = defaultdict(list)
    for row in cases() + transfer():
        if row["expected"] is None:
            continue
        prefix = chat_ids(model.tokenizer, row["prompt"])
        groups[len(prefix)].append((row["id"], prefix))
    rows = {}
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        print(SIZE, e.allocated, flush=True)
        for n, batch in sorted(groups.items()):
            r = make_route("w12kv8", n)
            if n < r.splits:
                r = replace(r, splits=4)
            with Program(e, r, n, ()) as g:
                for k, prefix in batch:
                    ids, raw = read_number(g, prefix, digits)
                    record = dict(ids=ids, raw=raw, text=model.tokenizer.decode(ids))
                    if k.startswith("T"):
                        old = restricted(g, prefix, digits, 5)
                        record["grammar"] = model.tokenizer.decode(old)
                    rows[k] = record
    write(out, dict(size=SIZE, revision=model.revision, rows=rows))
    for group in (cases(), transfer()):
        print(
            sum(rows[q["id"]]["text"] == q["expected"] for q in group if q["expected"] is not None)
        )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    run(p.model_dir, p.out)
