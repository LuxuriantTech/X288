"""Replay R6 projection evidence, check analytic limits and run fault controls."""
import argparse
import copy
import json
import math
from pathlib import Path
import re

import run


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(items):
    result = dict(items)
    require(len(items) == len(result), "duplicate JSON key")
    return result


def same(a, b):
    # JSON's booleans and floating-point values must not silently pass as integers.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def verify(record, reference, require_gpu=False):
    require(type(record) is dict and record.keys() == reference.keys(), "unexpected root fields")
    backend, info = record["backend"], record["cuda"]
    require(backend in ("cpu", "cuda"), "unknown backend")
    require(not require_gpu or backend == "cuda", "CUDA capture required")
    if backend == "cpu":
        require(info is None, "CPU record cannot include device measurements")
    else:
        require(type(info) is dict and set(info) == {
            "device", "capability", "cupy", "runtime", "driver", "kernel_ms"}, "CUDA fields")
        for key in ("device", "cupy"):
            require(type(info[key]) is str and info[key].strip(), "missing " + key)
        require(type(info["capability"]) is str and re.fullmatch(r"[1-9][0-9]*\.[0-9]+", info["capability"]),
                "CUDA capability")
        for key in ("runtime", "driver"):
            require(type(info[key]) is int and info[key] > 0, "CUDA " + key)
        durations = info["kernel_ms"]
        require(type(durations) is list and len(durations) == len(run.SHAPES)
                and all(type(t) in (float, int) and math.isfinite(t) and t > 0 for t in durations),
                "CUDA durations")
    for key in ("schema", "source_sha256", "cases"):
        require(same(record[key], reference[key]), "reference mismatch in " + key)


def crosscheck(reference):
    # Closed forms for this specific tile layout. No use of the event scheduler.
    require(len(reference["cases"]) == 3, "missing workload")
    for case in reference["cases"]:
        n, k = case["n"], case["k"]
        tiles = k // (64 if case["mode"] == "DOT2" else 32)
        require(case["tiles_per_output"] == tiles and case["products"] == k*n, "arithmetic count")
        require(len(case["rows"]) == 18, "missing sweep")
        for row in case["rows"]:
            cores = row["cores"]
            low, rem = divmod(n, cores)
            high = low + int(rem != 0)
            conflict = row["mapping"] == "collide_low"
            # Every 32-word tile requires 64 reads and a store. Only the first
            # tile omits the seed read. On bank zero 512 reads serialize.
            expected = high * ((514 if conflict else 66) * tiles - 1)
            require(row["cycles"] == expected, "cycle bound")
            require(row["grants"] == n * (66 * tiles - 1), "transaction conservation")
            # With persistent RR, lane p waits 63*7+p cycles on each tile.
            lost = n // 8 * tiles * sum(range(441, 449)) if conflict else 0
            require(row["stalls"] == lost, "round-robin wait count")
            require(row["outputs_per_core"] == [low, high], "partition")


def reject(action, label):
    try:
        action()
    except ValueError:
        return
    raise ValueError("missed injected fault: " + label)


def controls(reference):
    # Tampered saved evidence, including a loss of precision in field types.
    for field in ("cycles", "grants", "stalls", "outputs_per_core", "mapping", "cores"):
        bad = copy.deepcopy(reference)
        row = bad["cases"][1]["rows"][11]
        row[field] = {"mapping": "collide_xor", "outputs_per_core": [11, 12],
                      "cores": 256.0}.get(field, 0)
        reject(lambda: verify(bad, reference), field)
    for field in ("runs_sha256", "output_sha256"):
        bad = copy.deepcopy(reference)
        bad["cases"][0][field] = "0"*64
        reject(lambda: verify(bad, reference), field)
    reject(lambda: verify(reference, reference, True), "CPU labelled as CUDA evidence")
    # Exercise the live comparison at the raw device boundary on a tiny case.
    k, n = 64, 8
    x, w = run.inputs(k, n, "DOT2")
    values = run.reference(x, w, "DOT2")
    records = run.island_model("spread_low", 1, 1)
    counts = [list(r) for r in records] + [[0]*5] * 248
    wrong = values[:]
    wrong[-1] += 1
    reject(lambda: run.evaluate(k, n, "DOT2", x, w, ([wrong], [counts])), "bad device output")
    counts[2][4] ^= 1
    reject(lambda: run.evaluate(k, n, "DOT2", x, w, ([values], [counts])), "bad winner sequence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=Path(__file__).with_name("results.json"))
    parser.add_argument("--require-gpu", action="store_true")
    args = parser.parse_args()
    record = json.loads(args.results.read_text(encoding="utf-8"), object_pairs_hook=unique)
    reference = run.build()
    crosscheck(reference)
    verify(record, reference, args.require_gpu)
    controls(reference)
    print(f"PASS {record['backend']} record | 54 schedules | 89,856 output comparisons "
          "| analytical counts | 11 negative controls")


if __name__ == "__main__":
    main()
