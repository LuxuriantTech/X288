"""Verify retained evidence with the Python standard library. No GPU replay."""
import json
from pathlib import Path

if __package__:
    from . import run
else:
    import run


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def positive(x):
    return type(x) is int and x > 0


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate JSON key")
    return result


def verify(doc, size):
    revision, count, _, digest = run.MODELS[size]
    fixed = dict(schema="qwen3-cuda-v1", model="Qwen/Qwen3-" + size, revision=revision,
                 manifest=digest, parameters=count, dtype="bf16", attention="sdpa",
                 batch=1, repeats=run.REPEATS, limit=run.LIMIT)
    versions = {"gpu", "python", "torch", "cuda", "transformers", "safetensors"}
    check(type(doc) is dict and doc.keys() == set(fixed) | versions |
          {"gpu_bytes", "rows", "summary"}, "top-level schema")
    for key, value in fixed.items():
        check(type(doc[key]) is type(value) and doc[key] == value, key)
    for key in versions:
        check(type(doc[key]) is str and doc[key].strip(), key)
    check(positive(doc["gpu_bytes"]), "GPU capacity")
    rows = doc["rows"]
    check(type(rows) is list and len(rows) == len(run.cases()), "prompt count")
    for row, (name, _, expected) in zip(rows, run.cases()):
        check(type(row) is dict and row.keys() == {"case", "expected", "input_tokens",
              "output", "tokens", "exact", "ns", "peak_bytes"}, "row schema")
        check(row["case"] == name and row["expected"] == expected, "prompt " + name)
        length = row["input_tokens"]
        low, high = (1600, 4096) if name == "retrieval" else (10, 256)
        check(positive(length) and low <= length <= high, name + " prompt length")
        peak = row["peak_bytes"]
        check(positive(peak) and 2 * count <= peak <= doc["gpu_bytes"], name + " peak")
        ids = row["tokens"]
        check(type(ids) is list and 1 <= len(ids) <= run.LIMIT and
              all(type(t) is int and 0 <= t < 151936 for t in ids), name + " token IDs")
        ended = ids[-1] in run.EOS
        check(not any(t in run.EOS for t in ids[:-1]) and (ended or len(ids) == run.LIMIT),
              name + " termination")
        text = row["output"]
        check(type(text) is str and (len(ids) != 1 or text == ""), name + " text")
        check(row["exact"] is (ended and text.strip() == expected), name + " score")
        samples = row["ns"]
        check(type(samples) is list and len(samples) == run.REPEATS, name + " repetitions")
        for pair in samples:
            check(type(pair) is list and len(pair) == 2 and positive(pair[0]) and
                  type(pair[1]) is int and (pair[1] > 0 if len(ids) > 1 else pair[1] == 0),
                  name + " timings")
    actual = doc["summary"]
    derived = run.summarize(rows)
    check(type(actual) is dict and actual.keys() == derived.keys() and
          all(type(actual[k]) is type(v) and actual[k] == v for k, v in derived.items()),
          "summary")
    return derived


def audit(folder):
    files = sorted(folder.glob("*.json"))
    check(files, "No recorded Qwen3 GPU evidence")
    sizes = {f"qwen3-{s}.json": s for s in run.MODELS}
    for path in files:
        check(path.name in sizes and 0 < path.stat().st_size < 10000, "file " + path.name)
        doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        print(path.name, verify(doc, sizes[path.name]))
    return len(files)


if __name__ == "__main__":
    try:
        print("Verified GPU record count:", audit(Path(__file__).resolve().parent))
    except (ValueError, OSError, ArithmeticError) as err:
        raise SystemExit(f"Inference audit failed: {err}")
