"""Standalone R5 Optdigits neural network. Expected words stay on the host."""

from functools import lru_cache
import hashlib
from pathlib import Path
from random import Random
from struct import pack, unpack

D, H, C, BATCH, P, STEPS, TILE = 64, 16, 10, 10, 1210, 4, 242
LR = 1/16
X, T, W, V, RATE = 0, 1950, 2050, 3090, 3260
ACT, SCORE, DELTA, GRAD, SSE = 3261, 3431, 3531, 3691, 3933
SEED, NEG, RELU, GATE = 2, 4, 8, 16
DATA = Path(__file__).resolve().parents[1] / "inference"


def read(ext):
    for line in (DATA / f"optdigits.{ext}").read_text(encoding="ascii").splitlines():
        *x, y = map(int, line.split(","))
        yield tuple(x), y


def balanced(rows, repeats):
    index = [[i for i, (_, y) in enumerate(rows) if y == c] for c in range(C)]
    return tuple(group[k] for k in range(repeats) for group in index)


def centered(rows, center):
    return tuple((tuple(v/16 - m for v, m in zip(row, center, strict=True)), y)
                 for row, y in rows)


def fit(rows):
    """Fixed initialization from training rows alone. No gradient updates here."""
    center = tuple(round(sum(col)*4 / len(rows))/64 for col in zip(*(x for x, _ in rows)))
    data = centered(rows, center)
    rng = Random(5288)
    theta = []
    for c in range(C):
        group = [x for x, y in data if y == c]
        sums = [sum(col) for col in zip(*group)]
        norm = sum(v*v for v in sums)**0.5
        theta.extend(round(2048*v/norm)/4096 for v in sums)
        theta.append(1/8)
    for _ in range(H-C):
        theta.extend(rng.randint(-64, 64)/1024 for _ in range(D))
        theta.append(1/8)
    for c in range(C):
        theta.extend(0.75*(c == j) - 1/16 for j in range(C))
        theta.extend(rng.randint(-32, 32)/1024 for _ in range(H-C))
        theta.append(0)
    return data, center, tuple(theta)


RAW_TRAIN = tuple(read("tra"))
ALL_TRAIN, CENTER, INITIAL = fit(RAW_TRAIN)
TRAIN_IDS = balanced(ALL_TRAIN, 1)
TRAIN = tuple(ALL_TRAIN[i] for i in TRAIN_IDS)
ALL_TEST = centered(read("tes"), CENTER)
TEST_IDS = balanced(ALL_TEST, 2)
HELDOUT = tuple(ALL_TEST[i] for i in TEST_IDS)


def bits(x):
    return unpack(">I", pack(">f", x))[0]


def value(word):
    return unpack(">f", pack(">I", word))[0]


@lru_cache(maxsize=16384)
def bf(word):
    return value((word + 0x7fff + ((word >> 16) & 1)) & 0xffff0000)


def image():
    initial = {RATE: bits(LR / BATCH)}
    for i, (x, y) in enumerate(TRAIN + HELDOUT):
        for j, v in enumerate(x + (1,)):
            initial[X + (D+1)*i + j] = bits(v)
        if i < BATCH:
            for c in range(C):
                initial[T + i*C + c] = bits(int(c == y))
            initial[ACT + i*(H+1) + H] = bits(1)
    for k, w in enumerate(INITIAL):
        initial[W + k] = bits(w)
    return initial


def command(a, b, d, n=1, sa=1, sb=1, flags=0, g=0):
    return a | b << 12 | d << 24 | g << 36 | n << 48 | sa << 56 | sb << 64 | flags << 72


def oracle(memory, cmd):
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
    initial = image()
    memory = initial.copy()
    train = []

    def emit(label, commands):
        jobs = [(cmd, oracle(memory, cmd)) for cmd in commands]
        train.append({"label": label, "jobs": jobs})
        memory.update((cmd >> 24 & 4095, word) for cmd, word in jobs)

    def forward(prefix, start):
        emit(prefix + "_relu", (
            command(X + (start+i)*(D+1), W + h*(D+1), ACT + i*(H+1) + h, D+1, flags=RELU)
            for i in range(BATCH) for h in range(H)))
        emit(prefix + "_score", (
            command(ACT + i*(H+1), V + c*(H+1), SCORE + i*C + c, H+1)
            for i in range(BATCH) for c in range(C)))

    def gradient(k):
        dest = GRAD + k % TILE
        if k < H*(D+1):
            h, j = divmod(k, D+1)
            return command(X + j, DELTA + h, dest, BATCH, D+1, H)
        c, h = divmod(k - H*(D+1), H+1)
        return command(ACT + h, SCORE + c, dest, BATCH, H+1, C)

    for tile in range(2):
        forward(f"pre_heldout{tile}", (tile+1)*BATCH)
    for step in range(STEPS):
        prefix = f"s{step:02d}"
        forward(prefix, 0)
        emit(prefix + "_residual", (
            command(T + i, X + D, SCORE + i, flags=SEED | NEG) for i in range(BATCH*C)))
        derivatives = [command(SCORE, SCORE, SSE, BATCH*C)]
        derivatives.extend(command(SCORE + i*C, V + h, DELTA + i*H + h,
                                   C, 1, H+1, flags=GATE, g=ACT + i*(H+1) + h)
                           for i in range(BATCH) for h in range(H))
        emit(prefix + "_sse_delta", derivatives)
        # Delta and residual are frozen before the first parameter tile changes.
        for tile in range(P // TILE):
            indices = range(tile*TILE, (tile+1)*TILE)
            emit(f"{prefix}_gradients{tile}", (gradient(k) for k in indices))
            emit(f"{prefix}_sgd{tile}", (
                command(GRAD + k % TILE, RATE, W + k, flags=SEED | NEG) for k in indices))
    forward("post_train", 0)
    for tile in range(2):
        forward(f"post_heldout{tile}", (tile+1)*BATCH)
    return {"initial": initial, "train": train}


def parameters(stores, step=STEPS-1):
    return [stores[f"s{step:02d}_sgd{k // TILE}"][W+k] for k in range(P)]


def metrics(rows, samples):
    loss = 0.0
    correct = ties = 0
    for scores, (_, y) in zip(rows, samples, strict=True):
        best = max(scores)
        correct += scores.index(best) == y
        ties += scores.count(best) > 1
        for c, s in enumerate(scores):
            loss += (s - int(c == y))**2
    return {"samples": len(samples), "correct": correct, "accuracy": correct / len(samples),
            "loss": loss / (2 * len(samples)), "ties": ties}


def score(stores):
    def scores(label):
        batch = stores[label + "_score"]
        return [[value(batch[SCORE + i*C + c]) for c in range(C)] for i in range(BATCH)]

    result = {}
    for key, prefix, train in (("initial", "pre", "s00"), ("final", "post", "post_train")):
        selected = scores(prefix + "_heldout0") + scores(prefix + "_heldout1")
        result[key] = {"train": metrics(scores(train), TRAIN),
                       "heldout": metrics(selected, HELDOUT)}
    final = parameters(stores)
    result.update(updates=STEPS, parameters=P,
                  changed_parameters=sum(word != bits(w) for word, w in zip(final, INITIAL)),
                  batch_loss=[value(stores[f"s{i:02d}_sse_delta"][SSE]) / (2*BATCH)
                              for i in range(STEPS)],
                  final_parameters_sha256=hashlib.sha256(
                      b"".join(pack(">I", word) for word in final)).hexdigest())
    return result


def full_test(stores):
    """CPU-only evaluation of all test digits using captured final FP32 parameters."""
    def evaluate(words):
        theta = [bf(w) for w in words]
        hidden = [theta[65*h:65*h+65] for h in range(H)]
        output = [theta[1040+17*c:1040+17*c+17] for c in range(C)]

        def dot(row, weights):
            total = 0.0
            for x, w in zip(row, weights, strict=True):
                total = value(bits(total + x*w))
            return total

        predictions = []
        # Centered pixel values are multiples of 1/64 within [-1, 1], exact in BF16.
        for x, _ in ALL_TEST:
            a = [bf(bits(max(0.0, dot(x + (1,), row)))) for row in hidden] + [1]
            predictions.append([dot(a, row) for row in output])
        return metrics(predictions, ALL_TEST)

    return {"initial": evaluate(map(bits, INITIAL)), "final": evaluate(parameters(stores))}
