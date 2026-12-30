"""Verify the frozen arithmetic prompts on the complete v2.2 decoding path."""

import argparse
from collections import defaultdict
from pathlib import Path
import arith22


def collect(engine, model, out):
    from backend import encode_chat
    from live import complete
    from scale import write
    from shape import SIZE
    from study import make_route
    from wide import DecodeBank, Program

    groups = defaultdict(list)
    for key, mode, chat in arith22.prompts():
        if mode == "assisted":
            prefix = encode_chat(model.tokenizer, chat)
            groups[len(prefix)].append((key, prefix))
    rows = {}
    with DecodeBank(engine, variant="vector") as bank:
        for n, batch in sorted(groups.items()):
            with Program(engine, make_route("w12kv8", n), n, (2, 4, 8), bank=bank) as graph:
                for key, prefix in batch:
                    rows[key] = dict(prefix=prefix, **complete(graph, prefix, 48, "vector"))
            engine.prefills.pop(n, None)
    write(out, dict(model=SIZE, revision=model.revision, method="vector", rows=rows))
    print("Integrated arithmetic", SIZE, len(rows), flush=True)


def run(root, out):
    from device import GPU
    from engine import Engine
    from model.profiles import load
    from native import Libraries

    model = load(root)
    with GPU() as gpu, Libraries(gpu) as lib:
        engine = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        collect(engine, model, out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.model_dir, a.out)
