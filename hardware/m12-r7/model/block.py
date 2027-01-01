"""Integer reference for one X288 M12 R7 pre-norm causal Transformer block."""

from math import isqrt

T, D, H, F = 8, 32, 4, 64
HD = D // H
SEEDS = (288, 1207, 4711)
SIZES = dict(x=T * D, wq=D * D, wk=D * D, wv=D * D, wo=D * D, w1=F * D, w2=D * F)

# Nearest integer to 32767 * exp(-i/16). Independently checked by audit.py.
EXP = (
    32767, 30782, 28917, 27165, 25519, 23973, 22520, 21156, 19874, 18670, 17539, 16476,
    15478, 14540, 13659, 12832, 12054, 11324, 10638, 9993, 9388, 8819, 8285, 7783,
    7311, 6868, 6452, 6061, 5694, 5349, 5025, 4721, 4435, 4166, 3913, 3676,
    3454, 3244, 3048, 2863, 2690, 2527, 2374, 2230, 2095, 1968, 1849, 1737,
    1631, 1533, 1440, 1352, 1271, 1194, 1121, 1053, 989, 930, 873, 820,
    771, 724, 680, 639, 600, 564, 530, 498, 467, 439, 412, 387,
    364, 342, 321, 302, 283, 266, 250, 235, 221, 207, 195, 183,
    172, 162, 152, 143, 134, 126, 118, 111, 104, 98, 92, 86,
    81, 76, 72, 67, 63, 59, 56, 52, 49, 46, 43, 41,
    38, 36, 34, 32, 30, 28, 26, 25, 23, 22, 21, 19,
    18, 17, 16, 15, 14, 13, 12, 12, 11, 10, 10, 9,
    9, 8, 8, 7, 7, 6, 6, 6, 5, 5, 5, 4,
    4, 4, 4, 3, 3, 3, 3, 3, 2, 2, 2, 2,
    2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1,
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0,
)


def inputs(seed):
    """Generate a deterministic fixture with a single Park-Miller stream."""
    modulus = 2147483647
    if type(seed) is not int:
        raise TypeError("expected an integer seed")
    state = seed % modulus or 1
    data = {}
    for name, count in SIZES.items():
        limit = 32 if name == "x" else 4
        values = []
        for _ in range(count):
            state = (16807 * state) % modulus
            values.append(state % (2 * limit + 1) - limit)
        data[name] = values
    return data


def clip(value):
    return min(127, max(-127, value))


def rdiv(value, divisor):
    """Round to nearest, breaking ties away from zero, for positive divisors."""
    if divisor <= 0:
        raise ValueError("divisor must be positive")
    magnitude = (abs(value) + divisor // 2) // divisor
    return -magnitude if value < 0 else magnitude


def rmsnorm(x):
    result = []
    for start in range(0, len(x), D):
        row = x[start:start + D]
        den = sum(a * a for a in row) + D
        for a in row:
            num = (32 * a) ** 2 * D
            floor = isqrt(num // den)
            # Compare sqrt(num/den) with floor + 1/2 without truncating the ratio.
            mag = floor + (4 * num >= den * (2 * floor + 1) ** 2)
            result.append(clip(-mag if a < 0 else mag))
    return result


def linear(x, weights, width, divisor):
    result = []
    rows = [weights[i:i + width] for i in range(0, len(weights), width)]
    for start in range(0, len(x), width):
        row = x[start:start + width]
        for w in rows:
            dot = sum(a * b for a, b in zip(row, w))
            result.append(clip(rdiv(dot, divisor)))
    return result


def softmax(visible):
    peak = max(visible)
    lut = [EXP[peak - s] if peak - s < len(EXP) else 0 for s in visible]
    total = sum(lut)
    return [rdiv(127 * n, total) for n in lut]


def attention(q, k, v):
    scores, prob, ctx = [], [], []
    for t in range(T):
        for h in range(H):
            offsets = [s * D + h * HD for s in range(T)]
            query = q[offsets[t]:offsets[t] + HD]
            row = [rdiv(sum(a * k[j + c] for c, a in enumerate(query)), 181)
                   for j in offsets]
            scores.extend(row)
            p = softmax(row[:t + 1]) + [0] * (T - t - 1)
            prob.extend(p)
            for c in range(HD):
                dot = sum(b * v[j + c] for j, b in zip(offsets, p))
                ctx.append(clip(rdiv(dot, 127)))
    return scores, prob, ctx


def forward(data):
    """Evaluate the full block. Each stage is a flat list in row-major order."""
    for name, count in SIZES.items():
        values = data[name]
        if len(values) != count:
            raise ValueError(f"{name} must contain {count} values")
        if any(type(n) is not int or abs(n) > 127 for n in values):
            raise ValueError(f"{name} must contain integers in [-127, 127]")
    x = data["x"]
    n1 = rmsnorm(x)
    q, k, v = (linear(n1, data[w], D, 16) for w in ("wq", "wk", "wv"))
    scores, prob, ctx = attention(q, k, v)
    proj = linear(ctx, data["wo"], D, 32)
    r1 = [clip(a + b) for a, b in zip(x, proj)]
    n2 = rmsnorm(r1)
    up = linear(n2, data["w1"], D, 16)
    act = [max(0, a) for a in up]
    down = linear(act, data["w2"], F, 32)
    y = [clip(a + b) for a, b in zip(r1, down)]
    return dict(n1=n1, q=q, k=k, v=v, scores=scores, prob=prob, ctx=ctx,
                proj=proj, r1=r1, n2=n2, up=up, act=act, down=down, y=y)
