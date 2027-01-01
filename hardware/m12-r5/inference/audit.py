"""Offline UCI split, retraining, signed DOT2 and classification checks."""

from hashlib import sha256
import json
from struct import unpack
import sys
import infer as p
from train import fit


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_split(name, counts):
    rows = p.dataset(name)
    check(len(rows) == sum(counts), "split size")
    check(all(len(x) == 64 and 0 <= min(x) <= max(x) <= 16 for x, _ in rows),
          "invalid pixel values")
    check([sum(y == c for _, y in rows) for c in range(10)] == counts, "class counts")
    return {x for x, _ in rows}


def signed_pair(word):
    check(0 <= word <= 65535, "input uses upper bits")
    return unpack("bb", word.to_bytes(2, "little"))


def replay(batch, matrix):
    """Decode packed SRAM and descriptors independently of the scalar oracle."""
    data = p.build(batch)
    rows = p.examples(batch)
    stage, = data["infer"]
    name = stage["label"]
    check(name == f"digits_{batch:03d}", "stage label")
    mem = data["initial"]
    check(set(mem) == set(range(2048, 2378 + 33*len(rows))), "input address set")
    vectors = [tuple(w) + (0,) for w in matrix] + [x + (64, 0) for x, _ in rows]
    for i, vector in enumerate(vectors):
        base = 2048 + 33*i
        unpacked = tuple(v for j in range(33) for v in signed_pair(mem[base+j]))
        check(unpacked == vector, "packed model or image mismatch")
    writes = {}
    check(len(stage["jobs"]) == len(rows)*10, "descriptor count")
    for idx, (cmd, ref) in enumerate(stage["jobs"]):
        i, c = divmod(idx, 10)
        a, b, d, g = (cmd >> s & 4095 for s in (0, 12, 24, 36))
        n, sa, sb, flags = (cmd >> s & 255 for s in (48, 56, 64, 72))
        check(cmd >> 80 == 0 and (g, n, sa, sb, flags) == (0, 33, 1, 1, 1),
              "invalid DOT2 encoding")
        check((a, b, d) == (2378 + i*33, 2048 + c*33, 3566 + idx), "address map")
        check(d not in mem and d not in writes and 2048 <= d <= 4095, "store hazard")
        acc = 0
        for k in range(n):
            x0, x1 = signed_pair(mem[a+sa*k])
            y0, y1 = signed_pair(mem[b+sb*k])
            acc = (acc + x0*y0 + x1*y1) % (2**32)
        check(acc == ref, f"DOT2 mismatch at {name}/{d}")
        writes[d] = acc
    scored = p.score({name: writes}, batch)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return scored, writes, sha256(canonical).hexdigest()


def controls(first):
    """A forced change must reach the scorer. Missing or invalid words must fail."""
    words = dict(first)
    label = "digits_000"
    words[3566] = 0xffffffff  # -1 signed
    words[3567] = words[3568] = 0x7fffffff
    altered = p.score({label: words})
    check(altered["predictions"][0] == 1 and altered["correct"] == 34 and
          altered["ties"] == 1, "signed store dependency or tie policy")
    for invalid in ({**words, 3566: -1}, {**words, 3566: 2**32}, {**words, 4095: 0},
                    {k: v for k, v in words.items() if k != 3566}):
        try:
            p.score({label: invalid})
        except ValueError:
            continue
        raise ValueError("invalid store map accepted")


def evidence():
    train_counts = [376, 389, 380, 389, 387, 376, 377, 387, 380, 382]
    test_counts = [178, 182, 177, 183, 181, 182, 181, 179, 174, 180]
    train = validate_split(p.TRAIN, train_counts)
    test = validate_split(p.TEST, test_counts)
    check(not train & test, "identical 64-pixel vectors in both splits")
    linear, matrix, scale = fit()
    check(matrix == p.weights(), "retraining mismatch")
    counts = [[0]*10 for _ in range(10)]
    samples, predictions, batches = [], [], []
    ties = 0
    stores_hash = sha256()
    for b in range(p.BATCHES):
        metrics, words, digest = replay(b, matrix)
        if b == 0:
            controls(words)
        for word in words.values():
            stores_hash.update(word.to_bytes(4, "little"))
        for i, row in enumerate(metrics["confusion"]):
            for j, count in enumerate(row):
                counts[i][j] += count
        samples.extend(p.examples(b))
        predictions.extend(metrics["predictions"])
        ties += metrics["ties"]
        batches.append({k: metrics[k] for k in ("batch", "samples", "correct", "ties")}
                       | {"program_sha256": digest})
    check(tuple(samples) == p.dataset(p.TEST), "split coverage or order")
    labels = [y for _, y in samples]
    check(list(map(sum, counts)) == test_counts, "confusion counts")
    correct = sum(row[c] for c, row in enumerate(counts))
    floats, ints = [], []
    for pixels, y in samples:
        for weights, output in ((linear, floats), (matrix, ints)):
            scores = [sum(a*b for a, b in zip(pixels, w)) + 64*w[-1] for w in weights]
            output.append(max(range(10), key=scores.__getitem__))
    check(ints == predictions, "packed predictions differ from direct classification")
    check(correct == sum(y == v for y, v in zip(labels, ints)) > 0.9*len(labels),
          "classification threshold or accounting")
    check(sum(b["correct"] for b in batches) == correct, "batch accounting")
    return {
        "scope": "Offline CPU reference only. Hardware execution is checked separately.",
        "dataset": {"doi": "10.24432/C50P49", "sha256": p.DIGESTS,
                    "training_class_counts": train_counts, "test_class_counts": test_counts,
                    "identical_pixel_vectors_across_splits": 0},
        "model": {"parameters": 650, "training_samples": sum(train_counts),
                  "ridge": 1, "bias_input": 64, "quantization_scale": round(scale, 9),
                  "weights_sha256": sha256((p.HERE / "weights.json").read_bytes()).hexdigest()},
        "inference": {"samples": len(labels), "classes": 10, "correct": correct,
                      "accuracy": correct / len(labels), "ties": ties, "confusion": counts,
                      "descriptors": len(labels)*10, "terms": len(labels)*330,
                      "int8_products_including_padding": len(labels)*660,
                      "stores_le32_sha256": stores_hash.hexdigest()},
        "controls": {"float64_correct": sum(a == b for a, b in zip(labels, floats)),
                     "quantization_prediction_changes": sum(a != b for a, b in zip(ints, floats)),
                     "training_majority_class": train_counts.index(max(train_counts)),
                     "majority_correct": labels.count(train_counts.index(max(train_counts))),
                     "zero_weights_correct": labels.count(0),
                     "signed_tie_and_mutation": "passed", "invalid_store_maps_rejected": 4},
        "batches": batches,
    }


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--write"]):
        raise SystemExit("usage: python -B -S inference/audit.py [--write]")
    results = evidence()
    raw = (json.dumps(results, indent=2, allow_nan=False) + "\n").encode("ascii")
    path = p.HERE / "results.json"
    if sys.argv[1:]:
        path.write_bytes(raw)
    check(path.read_bytes() == raw, "stale results.json")
    print("Optdigits CPU checks passed. Reproduced 650 coefficients and 17,970 scores.")
