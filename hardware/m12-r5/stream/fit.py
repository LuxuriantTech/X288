"""Reproduce the fixed random-feature fit and the full CPU evaluation with NumPy."""
import os
for name in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[name] = "1"

import argparse
import numpy as np
import run


def features(x, w):
    # Small integer inputs make all partial sums through the first layer exact.
    a = np.asarray([run.features(p) for p, _ in x], dtype=np.float64) @ w.T
    z = np.maximum(0, a).astype(np.float32).view(np.uint32)
    return ((z + 32767 + ((z >> 16) & 1)) & np.uint32(0xffff0000)).view(np.float32)


def fit():
    train = run.infer.dataset(run.infer.TRAIN)
    w = np.asarray(run.hidden(), dtype=np.float64)
    x = features(train, w).astype(np.float64)
    y = np.eye(10, dtype=np.float64)[[label for _, label in train]]
    xmean, ymean = x.mean(axis=0), y.mean(axis=0)
    x -= xmean
    y -= ymean
    beta = np.linalg.solve(x.T @ x + 10000 * np.eye(run.WIDTH), x.T @ y)
    bias = ymean - xmean @ beta
    # Common power-of-two scaling. R5 only uses the winning index.
    out = np.rint(np.column_stack([beta.T, bias]) * (1 << 20)).astype(np.int32)
    test = run.infer.dataset(run.infer.TEST)
    z = features(test, w).astype(np.float64)
    v = np.array([[run.round_operand(q) for q in row[:-1]] for row in out.tolist()])
    score = np.broadcast_to(out[:, -1], (len(test), 10)).astype(np.float32)
    for k in range(run.WIDTH):
        score = (score + z[:, k:k+1] * v[:, k]).astype(np.float32)
    tied = (score == score.max(axis=1, keepdims=True)).sum(axis=1) > 1
    correct = (score.argmax(axis=1) == np.array([label for _, label in test])).sum()
    return dict(output=out.tolist(), cpu=dict(
        correct=int(correct), samples=len(test), ties=int(tied.sum()),
        scores_sha256=run.digest(score.astype("<f4").tobytes()),
        first_logits=score[:run.BATCH].view(np.uint32).tolist()))


if __name__ == "__main__":
    option = argparse.ArgumentParser(description=__doc__)
    option.add_argument("--write", action="store_true")
    args = option.parse_args()
    result = fit()
    run.check_json("fit.json", result, args.write)
    print("Fixed fit and CPU inference", result["cpu"]["correct"], "/", result["cpu"]["samples"])
