"""R5 resident mini-batch training. Only initial words and descriptors enter the DUT."""

import hashlib
from random import Random
from struct import pack, unpack

D, H, N, BATCH, TILE, EPOCHS = 16, 12, 32, 8, 16, 2
P = (D + 1) * H + H + 1
STEPS = EPOCHS * (N // BATCH)
LR = 0.75
X, T, W, V, RATE = 0, 1088, 1120, 1324, 1337
ACT, SCORE, DELTA, GRAD, SSE = 1338, 1546, 1562, 1658, 1875
SEED, NEG, RELU, GATE = 2, 4, 8, 16


def examples(seed):
    """Two draws per orientation and location, with each draw and its negative."""
    rng = Random(seed)
    data = []
    for _ in range(2):
        for line in range(4):
            for target in (-1, 1):
                pixels = []
                for k in range(D):
                    index = k % 4 if target < 0 else k // 4
                    intensity = 0.75 if index == line else -0.25
                    pixels.append(intensity + rng.randint(-8, 8) / 64)
                for sign in (-1, 1):
                    data.append((tuple(sign * x for x in pixels), target))
    rng.shuffle(data)
    return tuple(data)


TRAIN, HELDOUT = examples(5288), examples(6288)


def weights():
    rng = Random(1288)
    return [rng.randint(-64, 64) / 256 for _ in range(P)]


def bits(x):
    return unpack(">I", pack(">f", x))[0]


def value(word):
    return unpack(">f", pack(">I", word))[0]


def bf(word):
    return value((word + 0x7fff + ((word >> 16) & 1)) & 0xffff0000)


def image():
    initial = {RATE: bits(LR / BATCH)}
    for i, (x, target) in enumerate(TRAIN + HELDOUT):
        for j, v in enumerate(x + (1,)):
            initial[X + (D + 1)*i + j] = bits(v)
        if i < N:
            initial[T + i] = bits(target)
    for i in range(TILE):
        initial[ACT + (H + 1)*i + H] = bits(1)
    for k, w in enumerate(weights()):
        initial[W + k] = bits(w)
    return initial


def command(a, b, d, n=1, sa=1, sb=1, flags=0, g=0):
    return a | b << 12 | d << 24 | g << 36 | n << 48 | sa << 56 | sb << 64 | flags << 72


def oracle(memory, cmd):
    """Host scoreboard. audit.py checks each result with exact rational tensor math."""
    a, b, d, g = (cmd >> shift & 4095 for shift in (0, 12, 24, 36))
    n, sa, sb, flags = (cmd >> shift & 255 for shift in (48, 56, 64, 72))
    acc = memory[d] if flags & SEED else 0
    for i in range(n):
        product = bf(memory[a + i*sa]) * bf(memory[b + i*sb])
        result = value(acc) + (-product if flags & NEG else product)
        acc = bits(result) if result else 0
    if flags & RELU and value(acc) <= 0:
        return 0
    if flags & GATE and value(memory[g]) <= 0:
        return 0
    return acc


def build():
    """Compile the fixed schedule. Commands never depend on oracle results."""
    initial = image()
    memory = initial.copy()
    train = []

    def emit(label, commands):
        jobs = [(cmd, oracle(memory, cmd)) for cmd in commands]
        train.append({"label": label, "jobs": jobs})
        memory.update((cmd >> 24 & 4095, word) for cmd, word in jobs)

    def forward(prefix, start, count):
        emit(prefix + "_relu", (
            command(X + (start+i)*(D+1), W + h*(D+1), ACT + i*(H+1) + h, D+1, flags=RELU)
            for i in range(count) for h in range(H)))
        emit(prefix + "_score", (
            command(ACT + i*(H+1), V, SCORE + i, H+1) for i in range(count)))

    def evaluate(prefix):
        for split, start in (("train", 0), ("heldout", N)):
            for tile in range(N // TILE):
                forward(f"{prefix}_{split}{tile}", start + tile*TILE, TILE)

    evaluate("pre")
    for step in range(STEPS):
        start = (step * BATCH) % N
        prefix = f"s{step:02d}"
        forward(prefix, start, BATCH)
        emit(prefix + "_residual", (
            command(T + start + i, X + D, SCORE + i, flags=SEED | NEG) for i in range(BATCH)))
        derivatives = [command(SCORE, SCORE, SSE, BATCH)]
        derivatives.extend(command(SCORE + i, V + h, DELTA + i*H + h,
                                   flags=GATE, g=ACT + i*(H+1) + h)
                           for i in range(BATCH) for h in range(H))
        emit(prefix + "_sse_delta", derivatives)
        gradients = [command(X + start*(D+1) + j, DELTA + h, GRAD + h*(D+1) + j,
                             BATCH, D+1, H)
                     for h in range(H) for j in range(D+1)]
        gradients.extend(command(ACT + h, SCORE, GRAD + H*(D+1) + h, BATCH, H+1, 1)
                         for h in range(H+1))
        emit(prefix + "_gradients", gradients)
        emit(prefix + "_sgd", (
            command(GRAD + k, RATE, W + k, flags=SEED | NEG) for k in range(P)))
    evaluate("post")
    return {"initial": initial, "train": train}


def score(stores):
    """Reduce captured stores by label and address. Missing observations fail closed."""
    metrics = {}
    for key, prefix in (("initial", "pre"), ("final", "post")):
        metrics[key] = {}
        for split, data in (("train", TRAIN), ("heldout", HELDOUT)):
            scores = [value(stores[f"{prefix}_{split}{i // TILE}_score"][SCORE + i % TILE])
                      for i in range(N)]
            pairs = [(s, target) for s, (_, target) in zip(scores, data, strict=True)]
            hits = sum((s > 0) == (target > 0) for s, target in pairs)
            squares = [(s - target)**2 for s, target in pairs]
            # Fixed-order binary64 reduction, independent of changes to Python's sum().
            loss = 0.0
            for square in squares:
                loss += square
            metrics[key][split] = {"samples": N, "correct": hits, "accuracy": hits / N,
                                   "loss": loss / (2*N)}
    final = [stores[f"s{STEPS-1:02d}_sgd"][W + i] for i in range(P)]
    metrics.update(updates=STEPS, parameters=P,
                   changed_parameters=sum(word != bits(w) for word, w in zip(final, weights())),
                   batch_loss=[value(stores[f"s{i:02d}_sse_delta"][SSE]) / (2*BATCH)
                               for i in range(STEPS)],
                   final_parameters_sha256=hashlib.sha256(
                       b"".join(pack(">I", word) for word in final)).hexdigest())
    return metrics
