"""Reproduce the 650 quantized coefficients using only the training split."""

import json
import sys
import infer as p


def solve(a, b):
    """Solve A X = B for ten RHS columns by pivoted Gauss-Jordan elimination."""
    rows = [r + s for r, s in zip(a, b, strict=True)]
    n = len(rows)
    for i in range(n):
        best = max(range(i, n), key=lambda k: abs(rows[k][i]))
        rows[i], rows[best] = rows[best], rows[i]
        pivot = rows[i][i]
        rows[i] = [v / pivot for v in rows[i]]
        for k, row in enumerate(rows):
            if k != i:
                rows[k] = [x - row[i]*y for x, y in zip(row, rows[i])]
    return [r[n:] for r in rows]


def fit():
    train = p.dataset(p.TRAIN)
    groups = [[x for x, y in train if y == c] for c in range(p.CLASSES)]
    means = [[sum(col)/len(g) for col in zip(*g)] for g in groups]
    # Within-class scatter = total second moment - between-group contribution.
    cols = list(zip(*(x for x, _ in train)))
    covariance = []
    for i, col in enumerate(cols):
        row = []
        for j, other in enumerate(cols):
            moment = sum(x*y for x, y in zip(col, other))
            correction = sum(len(g)*m[i]*m[j] for g, m in zip(groups, means))
            row.append((moment - correction)/(len(train) - p.CLASSES) + int(i == j))
        covariance.append(row)
    solved = solve(covariance, [list(row) for row in zip(*means)])
    linear = []
    for w, m in zip(zip(*solved), means):
        intercept = -0.5 * sum(a*b for a, b in zip(w, m))
        linear.append([*w, intercept / p.BIAS])
    scale = 127 / max(abs(v) for row in linear for v in row)
    quantized = [[round(v*scale) for v in row] for row in linear]
    return linear, quantized, scale


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--write"]):
        raise SystemExit("usage: python -B -S train.py [--write]")
    _, q, _ = fit()
    if sys.argv[1:]:
        raw = "[\n  " + ",\n  ".join(map(json.dumps, q)) + "\n]\n"
        (p.HERE / "weights.json").write_bytes(raw.encode("ascii"))
    if q != p.weights():
        raise SystemExit("frozen weights disagree with training")
    print("Reproduced all 650 INT8 coefficients from optdigits.tra.")
