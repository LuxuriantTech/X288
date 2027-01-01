# SPDX-License-Identifier: Apache-2.0
"""Offline structural and arithmetic checks on the recorded GPU experiment."""
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = {
    "schema": 1, "revision": "c14481c5f31ceb00f72b48eec311e468950a755f",
    "sha256": {
        "optdigits.tra": "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd",
        "optdigits.tes": "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8",
    },
    "tf32": False, "epochs": 20, "batch": 256, "lr": 0.001, "weight_decay": 0.01,
    "train_n": 3823, "test_n": 1797,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def validate(record):
    for key, value in EXPECTED.items():
        require(type(record[key]) is type(value) and record[key] == value, key)
    for key in ("python", "torch", "cuda", "gpu"):
        require(isinstance(record[key], str) and record[key].strip(), key)
    sm = record["sm"]
    require(len(sm) == 2 and all(type(x) is int and x >= 0 for x in sm) and sm[0] >= 8, "SM")
    order = [(w, s, p) for w in (128, 2048) for s, modes in
             ((288, ("fp32", "bf16")), (1206, ("bf16", "fp32"))) for p in modes]
    require(len(record["runs"]) == len(order), "eight runs required")
    starts = {}
    for row, (w, s, p) in zip(record["runs"], order):
        require((row["width"], row["seed"], row["precision"]) == (w, s, p), "paired run order")
        n = (64 + 1) * w + (w + 1) * w + (w + 1) * 10
        require(type(row["parameters"]) is int and row["parameters"] == n, "trainable parameters")
        require(row["steps"] == math.ceil(3823 / 256) * 20, "optimizer steps")
        require(positive(row["cuda_ms"]) and positive(row["wall_s"]), "timing")
        require(type(row["peak_allocated_bytes"]) is int and
                row["peak_allocated_bytes"] >= 16 * n, "weights, gradients and AdamW moments")
        updates = row["max_abs_updates"]
        require(len(updates) == 6 and all(map(positive, updates)), "weight and bias changes")
        for stage, total in (("before", 3823), ("train", 3823), ("test", 1797)):
            score = row[stage]
            k = score["correct"]
            require(type(k) is int and 0 <= k <= total, stage + " count")
            require(score["accuracy"] == round(k / total, 8), stage + " accuracy")
            require(positive(score["loss"]) or score["loss"] == 0.0, stage + " cross-entropy")
        require(row["before"] == starts.setdefault((w, s), row["before"]), "unpaired initial scores")
        require(row["train"]["loss"] < row["before"]["loss"], "training loss reduction")
        require(row["train"]["correct"] > row["before"]["correct"], "training accuracy gain")


def read(path):
    raw = path.read_bytes()
    require(len(raw) < 12000, "record size")
    return json.loads(raw)


if __name__ == "__main__":
    validate(read(HERE / "results.json"))
    print("PASS training: 8 paired GPU runs, parameter counts, updates, scores and resource fields")
