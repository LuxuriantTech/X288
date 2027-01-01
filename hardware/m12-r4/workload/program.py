"""M12 R4 descriptor streams. Only the initial image and descriptors feed RTL."""

from random import Random
from struct import pack, unpack

N, H, STEPS = 16, 6, 12
LR = 0.25
SAMPLES = tuple((x, y, 1 if x * y < 0 else -1)
                for x in (-1, -0.5, 0.5, 1) for y in (-1, -0.5, 0.5, 1))
# Two feature columns and a bias column. Each hidden row also ends in a one.
X, T, W, V, RATE, ACT, SCORE, DELTA, GRAD, SSE = 0, 48, 64, 82, 89, 90, 202, 218, 314, 339
PARAMETERS = H * 3 + H + 1
IMAGE, TEMPLATE, LOGIT = 2048, 3128, 3308
PAIRS = 18
DOT2, SEED, NEG, RELU, GATE = 1, 2, 4, 8, 16

# Original 5 x 7 digit templates, most significant bit at the left of each row.
GLYPHS = (
    (14, 17, 19, 21, 25, 17, 14),
    (4, 12, 4, 4, 4, 4, 14),
    (14, 17, 1, 2, 4, 8, 31),
    (30, 1, 1, 14, 1, 1, 30),
    (2, 6, 10, 18, 31, 2, 2),
    (31, 16, 16, 30, 1, 1, 30),
    (14, 16, 16, 30, 17, 17, 14),
    (31, 1, 2, 4, 8, 8, 8),
    (14, 17, 17, 14, 17, 17, 14),
    (14, 17, 17, 15, 1, 1, 14),
)


def weights():
    rng = Random(1288)
    return [rng.randint(-64, 64) / 64 for _ in range(PARAMETERS)]


def digits():
    """Frozen bipolar templates and six noisy observations per digit."""
    templates = [[1 if row & (1 << bit) else -1 for row in glyph
                  for bit in range(4, -1, -1)] for glyph in GLYPHS]
    rng = Random(4288)
    examples = []
    for label, glyph in enumerate(templates):
        for count in range(2, 8):
            flipped = set(rng.sample(range(35), count))
            pixels = [v * rng.randint(40, 120) * (-1 if i in flipped else 1)
                      for i, v in enumerate(glyph)]
            examples.append((pixels, label))
    rng.shuffle(examples)
    return templates, examples


def bits(x):
    return unpack(">I", pack(">f", x))[0]


def value(word):
    return unpack(">f", pack(">I", word))[0]


def bf(word):
    return value((word + 0x7fff + ((word >> 16) & 1)) & 0xffff0000)


def byte(word, shift):
    return ((word >> shift & 255) ^ 128) - 128


def image():
    initial = {RATE: bits(LR / N)}
    for i, (x, y, target) in enumerate(SAMPLES):
        for j, v in enumerate((x, y, 1)):
            initial[X + 3*i + j] = bits(v)
        initial[T + i] = bits(target)
        initial[ACT + (H+1)*i + H] = bits(1)
    for k, w in enumerate(weights()):
        initial[W + k] = bits(w)
    templates, examples = digits()
    for base, rows in ((IMAGE, [row for row, _ in examples]), (TEMPLATE, templates)):
        for i, row in enumerate(rows):
            padded = row + [0]
            for k in range(PAIRS):
                initial[base + i*PAIRS + k] = (padded[2*k] & 255) | ((padded[2*k+1] & 255) << 8)
    return initial


def command(a, b, d, n=1, sa=1, sb=1, flags=0, g=0):
    return a | b << 12 | d << 24 | g << 36 | n << 48 | sa << 56 | sb << 64 | flags << 72


def oracle(memory, cmd):
    """Offline scoreboard. The audit checks every word by separate tensor math."""
    a, b, d, g = (cmd >> shift & 4095 for shift in (0, 12, 24, 36))
    n, sa, sb, flags = (cmd >> shift & 255 for shift in (48, 56, 64, 72))
    acc = memory[d] if flags & SEED else 0
    for i in range(n):
        x, y = memory[a + i*sa], memory[b + i*sb]
        if flags & DOT2:
            acc = (acc + byte(x, 0)*byte(y, 0) + byte(x, 8)*byte(y, 8)) & 0xffffffff
        else:
            p = bf(x) * bf(y)
            z = value(acc) + (-p if flags & NEG else p)
            acc = bits(z) if z else 0
    if flags & RELU and value(acc) <= 0:
        return 0
    if flags & GATE and value(memory[g]) <= 0:
        return 0
    return acc


def build():
    """Return one initial image and two streams with a barrier after each stage."""
    initial = image()
    memory = initial.copy()
    train, infer = [], []

    def emit(stream, label, commands):
        jobs = [(cmd, oracle(memory, cmd)) for cmd in commands]
        stream.append({"label": label, "jobs": jobs})
        memory.update((cmd >> 24 & 4095, word) for cmd, word in jobs)

    for step in range(STEPS + 1):
        prefix = f"s{step:02d}_"
        emit(train, prefix + "relu", (
            command(X + i*3, W + h*3, ACT + i*(H+1) + h, 3, flags=RELU)
            for i in range(N) for h in range(H)))
        emit(train, prefix + "score", (
            command(ACT + i*(H+1), V, SCORE + i, H+1) for i in range(N)))
        # Retain the FP32 score as the destination seed. Subtract the target.
        emit(train, prefix + "residual", (
            command(T + i, X + 2, SCORE + i, flags=SEED | NEG) for i in range(N)))
        errors = [command(SCORE, SCORE, SSE, N)]
        if step < STEPS:
            errors.extend(command(SCORE + i, V + h, DELTA + i*H + h,
                                  flags=GATE, g=ACT + i*(H+1) + h)
                          for i in range(N) for h in range(H))
        emit(train, prefix + "sse_delta", errors)
        if step == STEPS:
            break
        grads = [command(X + j, DELTA + h, GRAD + h*3 + j, N, 3, H)
                 for h in range(H) for j in range(3)]
        grads.extend(command(ACT + h, SCORE, GRAD + 3*H + h, N, H+1, 1)
                     for h in range(H+1))
        emit(train, prefix + "gradients", grads)
        emit(train, prefix + "sgd", (
            command(GRAD + k, RATE, W + k, flags=SEED | NEG)
            for k in range(PARAMETERS)))

    emit(infer, "digit_logits", (
        command(IMAGE + i*PAIRS, TEMPLATE + c*PAIRS, LOGIT + 10*i + c, PAIRS, flags=DOT2)
        for i in range(60) for c in range(10)))
    return {"initial": initial, "train": train, "infer": infer}


def trace_map():
    """Addresses are absolute SRAM word indices. See README for reduction rules."""
    return {
        "train": {
            "targets": [t for _, _, t in SAMPLES],
            "score": list(range(SCORE, SCORE + N)),
            "sse": SSE,
            "steps": [
                {"step": i, "score_stage": f"s{i:02d}_score",
                 "sse_stage": f"s{i:02d}_sse_delta",
                 "update_stage": f"s{i:02d}_sgd" if i < STEPS else None}
                for i in range(STEPS + 1)],
            "parameters": {
                "w1": [[W + h*3, W + h*3 + 1] for h in range(H)],
                "b1": [W + h*3 + 2 for h in range(H)],
                "w2": list(range(V, V + H)),
                "b2": V + H,
            },
        },
        "infer": {
            "stage": "digit_logits",
            "targets": [t for _, t in digits()[1]],
            "logits": [list(range(LOGIT + i*10, LOGIT + (i+1)*10)) for i in range(60)],
        },
    }
