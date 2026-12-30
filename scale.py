"""Matched 256-token prefixes. Each run loads just one precision of one checkpoint."""

import argparse, json, random
from pathlib import Path
from statistics import median
from model.profiles import load
from device import GPU
from engine import Engine
from shape import SIZE
from native import Libraries
from study import make_route, ROOT
from wide import Program
from generate import clipped
from meter import Meter

MODES = {"scalar": 1, "v1": "auto", "v2": "adaptive"}


def write(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run(path, precision, trials, output):
    table = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    print(SIZE, precision, "loading", flush=True)
    model = load(path)
    route = make_route("w4kv6" if precision == 4 else "w12kv8", 256)
    print("verified", model.revision, flush=True)
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter:
        engine = Engine(lib, model, 512, (precision,), route.kv, lanes=8)
        out = dict(
            checkpoint=SIZE,
            revision=model.revision,
            bits=precision,
            device=gpu.info["device"],
            driver=meter.driver,
            weights=engine.weights[precision].nbytes,
            allocated=engine.allocated,
            capacity=engine.cap,
            rows={k: {} for k in table},
            order=[],
        )
        print("GPU bytes", engine.allocated, flush=True)
        with Program(engine, route, 256, (2, 4, 8)) as graph:

            def measure(k, m):
                return graph.execute([table[k]["prefix"]], 32, MODES[m])

            for method in MODES:
                measure(next(iter(table)), method)
            for i in range(trials):
                order = [(k, m) for k in table for m in MODES]
                random.Random(2101 + i).shuffle(order)
                out["order"].append(order)
                for k, mode in order:
                    sample = measure(k, mode)
                    ids = sample.pop("ids")[0]
                    row = out["rows"][k]
                    if "ids" not in row:
                        row.update(
                            ids=ids,
                            text=model.tokenizer.decode(clipped(ids), skip_special_tokens=True),
                        )
                    if row["ids"] != ids:
                        raise ArithmeticError(f"Different greedy outputs on {SIZE} {k} {mode}")
                    row.setdefault(mode, []).append(sample)
                print("trial", i + 1, flush=True)
    write(output, out)
    print(
        {
            m: round(
                31e6
                * len(table)
                / sum(median(s["decode_us"] for s in r[m]) for r in out["rows"].values()),
                2,
            )
            for m in MODES
        }
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--bits", type=int, choices=(4, 12), default=12)
    a.add_argument("--trials", type=int, choices=range(1, 10), default=3)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    if SIZE == "8B" and p.bits == 12:
        a.error("The 8B W12 payload exceeds the test GPU budget. Use --bits 4.")
    run(p.model_dir, p.bits, p.trials, p.out)
