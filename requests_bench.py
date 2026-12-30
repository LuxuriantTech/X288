"""Stop-aware requests and independent NVML windows. No generated code is run."""

from pathlib import Path
import argparse, json, random, time
from dataclasses import replace
from collections import defaultdict
from hashlib import sha256
from device import GPU
from engine import Engine
from generate import chat_ids, clipped
from meter import Meter
from model.profiles import load
from native import Libraries
from study import make_route, ROOT
from shape import SIZE
from wide import Program
from live import complete
from workloads import cases
from scale import write

METHODS = ("scalar", "v1", "live")


def request_bench(path, output):
    if SIZE != "0.6B":
        raise ValueError("This campaign is defined for 0.6B")
    model = load(path)
    samples = cases()
    digest = sha256(json.dumps(samples, sort_keys=True).encode()).hexdigest()
    groups = defaultdict(list)
    for row in samples:
        prefix = chat_ids(model.tokenizer, row["prompt"])
        groups[len(prefix)].append((row, prefix))
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter:
        engine = Engine(lib, model, 512, (12,), "k16v8", lanes=8)
        out = dict(
            checkpoint=SIZE,
            revision=model.revision,
            device=gpu.info["device"],
            driver=meter.driver,
            cases_sha256=digest,
            seed=2206,
            max_tokens=48,
            rows=[],
            energy=[],
        )
        rng = random.Random(out["seed"])
        lengths = sorted(groups)
        rng.shuffle(lengths)
        for n in lengths:
            route = make_route("w12kv8", n)
            if n < route.splits:
                route = replace(route, splits=4)
            with Program(engine, route, n, (2, 4, 8)) as graph:
                # A warmup excludes the first dispatch of every graph.
                graph.execute([groups[n][0][1]], 10, 1)
                for w in (2, 4, 8):
                    graph.execute([groups[n][0][1]], 2, w)
                for row, prefix in groups[n]:
                    order = list(METHODS)
                    rng.shuffle(order)
                    record = dict(
                        id=row["id"], category=row["category"], prefix=prefix, order=order
                    )
                    for method in order:
                        r = complete(graph, prefix, out["max_tokens"], method)
                        ids = r["ids"]
                        if "ids" in record and record["ids"] != ids:
                            raise ArithmeticError(f"Different tokens on {row['id']} {method}")
                        record["ids"] = ids
                        record[method] = r
                    text = model.tokenizer.decode(clipped(ids), skip_special_tokens=False).strip()
                    record["text"] = text
                    record["correct"] = None if row["expected"] is None else text == row["expected"]
                    out["rows"].append(record)
            print("requests", len(out["rows"]), flush=True)
        # Separate energy sample. Each window uses the same fixed 12 prompts and 32 tokens.
        prompts = json.loads((ROOT / "holdout/inputs.json").read_bytes())
        with Program(engine, make_route("w12kv8", 256), 256, (2, 4, 8)) as graph:

            def window(m):
                for row in prompts.values():
                    complete(graph, row["prefix"], 32, m)

            for m in METHODS:
                window(m)
            for i in range(3):
                for m in METHODS[i:] + METHODS[:i]:
                    before = meter.mj()
                    start = time.perf_counter_ns()
                    count = 0
                    for row in prompts.values():
                        r = complete(graph, row["prefix"], 32, m)
                        count += len(r["ids"])
                    elapsed = (time.perf_counter_ns() - start) / 1e9
                    after = meter.mj()
                    if after <= before:
                        raise ArithmeticError("Unexpected counter")
                    out["energy"].append(
                        dict(
                            method=m,
                            round=i,
                            tokens=count,
                            start_mj=before,
                            end_mj=after,
                            seconds=elapsed,
                        )
                    )
            print("energy windows", len(out["energy"]), flush=True)
    write(output, out)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    request_bench(p.model_dir, p.out)
