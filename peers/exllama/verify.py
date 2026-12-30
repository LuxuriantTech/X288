"""Audit captured timings and compare generated IDs only after benchmarking."""
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
result_file = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "results.json"
result = json.loads(result_file.read_bytes())
holdout = here.parents[1] / "holdout"
inputs = (holdout / "inputs.json").read_bytes()
assert hashlib.sha256(inputs).hexdigest() == result["metadata"]["inputs_sha256"]
prompts = json.loads(inputs)
refs = json.loads((holdout / "records.json").read_bytes())
assert len(prompts) == 12 and len(result["trials"]) == 3
first = result["trials"][0]
rows = []
for trial in result["trials"]:
    assert list(trial) == list(prompts)
    for name, row in trial.items():
        assert len(row["ids"]) == 32 and row["ids"] == first[name]["ids"]
        assert all(type(i) is int and 0 <= i < 151936 for i in row["ids"])
        assert min(row["ttft_ms"], row["decode_ms"]) > 0
        assert math.isclose(row["ttft_ms"] + row["decode_ms"], row["total_ms"])
        rows.append(row)
assert len(result["warmup"]) == 1
for key, row in result["warmup"].items():
    assert row["ids"] == first[key]["ids"]
summary = result["medians_and_pooled_rates"]
for key in ("ttft_ms", "decode_ms", "total_ms"):
    assert math.isclose(summary[key], statistics.median(r[key] for r in rows))
for key, n, interval in [("decode_tokens_s_pooled", 31, "decode_ms"),
                        ("end_to_end_tokens_s_pooled", 32, "total_ms")]:
    assert math.isclose(summary[key], 1000*n*len(rows)/sum(r[interval] for r in rows))
matched = 0
positions = 0
for name, prompt in prompts.items():
    record = refs[name]
    assert len(prompt["prefix"]) == 256 and prompt["prefix"] == record["prefix"]
    target = record["greedy"][:32]
    assert len(target) == 32
    ids = first[name]["ids"]
    matched += ids == target
    positions += sum(x == y for x, y in zip(ids, target))
    if ids != target:
        print(name, "first divergence at output", next(i for i, (x, y) in enumerate(zip(ids, target), 1) if x != y))
print("36 measured requests verified. Exact greedy continuations", matched, "/ 12. Same-position IDs", positions, "/ 384.")
