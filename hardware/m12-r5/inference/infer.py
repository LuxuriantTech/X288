"""Optdigits linear classifier for the M12 DOT2 descriptor interface."""

import hashlib
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRAIN = "optdigits.tra"
TEST = "optdigits.tes"
DIGESTS = {
    TRAIN: "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd",
    TEST: "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8",
}
BATCH_SIZE, BATCHES = 36, 50
CLASSES, PIXELS, BIAS, PAIRS = 10, 64, 64, 33
WEIGHT, IMAGE, LOGIT = 2048, 2378, 3566


@lru_cache(maxsize=2)
def dataset(name):
    raw = (HERE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGESTS[name]:
        raise ValueError(f"{name} differs from the original UCI file")
    rows = (tuple(map(int, row.split(b","))) for row in raw.splitlines())
    return tuple((r[:-1], r[-1]) for r in rows)


def examples(batch):
    if type(batch) is not int or not 0 <= batch < BATCHES:
        raise ValueError("batch index must be an integer in 0..49")
    start = batch * BATCH_SIZE
    return dataset(TEST)[start:start + BATCH_SIZE]


def weights():
    rows = json.loads((HERE / "weights.json").read_bytes())
    if len(rows) != CLASSES or any(len(row) != PIXELS + 1 or any(
            type(x) is not int or abs(x) > 127 for x in row) for row in rows):
        raise ValueError("invalid weight matrix")
    return rows


def build(batch=0):
    """Emit one independent batch. Load only initial and the commands in jobs."""
    matrix = weights()
    features = [pixels + (BIAS,) for pixels, _ in examples(batch)]
    initial = {}
    for base, rows in ((WEIGHT, matrix), (IMAGE, features)):
        for i, row in enumerate(rows):
            padded = (*row, 0)
            for k in range(PAIRS):
                initial[base + i*PAIRS+k] = ((padded[2*k] & 255) |
                                             (padded[2*k+1] & 255) << 8)
    jobs = []
    for i, x in enumerate(features):
        for c, w in enumerate(matrix):
            a, b, d = IMAGE + i*PAIRS, WEIGHT + c*PAIRS, LOGIT + i*CLASSES + c
            cmd = a | b << 12 | d << 24 | PAIRS << 48 | 1 << 56 | 1 << 64 | 1 << 72
            expected = sum(v*t for v, t in zip(x, w, strict=True))
            jobs.append((cmd, expected & 0xffffffff))
    return {"initial": initial, "infer": [{"label": f"digits_{batch:03d}", "jobs": jobs}]}


def score(stores, batch=0):
    """Classify signed scores from committed words. Other stage labels are ignored."""
    data = examples(batch)
    words = stores[f"digits_{batch:03d}"]
    if set(words) != set(range(LOGIT, LOGIT + len(data)*CLASSES)):
        raise ValueError("incomplete or unexpected score addresses")
    if any(type(w) is not int or not 0 <= w < 2**32 for w in words.values()):
        raise ValueError("expected unsigned 32-bit store data")
    confusion = [[0]*CLASSES for _ in range(CLASSES)]
    predictions = []
    ties = 0
    for i, (_, y) in enumerate(data):
        scores = [(words[LOGIT + i*CLASSES + c] ^ 0x80000000) - 0x80000000
                  for c in range(CLASSES)]
        best = max(scores)
        pred = scores.index(best)
        predictions.append(pred)
        confusion[y][pred] += 1
        ties += scores.count(best) > 1
    correct = sum(row[i] for i, row in enumerate(confusion))
    return {"batch": batch, "samples": len(data), "correct": correct,
            "accuracy": correct / len(data), "ties": ties,
            "confusion": confusion, "predictions": predictions}
