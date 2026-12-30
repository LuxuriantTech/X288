"""Independent requests share one weight read. Throughput is aggregate across the group."""

import json, argparse
from pathlib import Path
from statistics import median
from random import Random
from contextlib import ExitStack
from device import GPU
from engine import Engine, require
from model import qwen
from native import Libraries
from bench import digest
from study import ROOT, make_route
from wide import Program


def run(w):
    # This subset is chosen by position in the frozen file, independent of answers.
    source = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    names = list(source)[:8]
    prefixes = [source[k]["prefix"] for k in names]
    rng = Random(10121)
    out = dict(revision=qwen.REVISION, seed=10121, names=names, results={})
    expected = {}
    for b in (1, 2, 4, 8):
        with ExitStack() as stack:
            g = stack.enter_context(GPU())
            l = stack.enter_context(Libraries(g))
            if b == 1:
                out.update(device=g.info, libraries=l.info)
            require(g.info == out["device"] and l.info == out["libraries"], "Device changed")
            e = Engine(l, w, 320, (12, 4), storage="k16v8", lanes=b, streams=b)
            methods = ["w12kv8", "w4kv6"]
            operators = {
                k: stack.enter_context(
                    Program(e, make_route(k, 256), 256, (b,) if b > 1 else (), parallel=b > 1)
                )
                for k in methods
            }
            data = out["results"][str(b)] = {}
            for k, op in operators.items():
                streams = []
                for j in range(0, 8, b):
                    streams += op.execute(prefixes[j : j + b], 32, b)["ids"]
                if b == 1:
                    expected[k] = streams
                require(expected[k] == streams, "Batched output changed for " + k)
                data[k] = dict(ids_sha256=[digest(s) for s in streams], passes=[])
            for _ in range(5):
                rng.shuffle(methods)
                for k in methods:
                    samples = []
                    for j in range(0, 8, b):
                        measurement = operators[k].execute(prefixes[j : j + b], 32, b)
                        require(measurement.pop("ids") == expected[k][j : j + b], "Unstable batch")
                        measurement.pop("trace")
                        samples.append(measurement)
                    data[k]["passes"].append(samples)
            print(
                b,
                {
                    m: round(
                        8 * 31e6 / median(sum(t["decode_us"] for t in s) for s in r["passes"]), 1
                    )
                    for m, r in data.items()
                },
                flush=True,
            )
    out["ids"] = expected
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    data = run(qwen.load(args.model_dir))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
