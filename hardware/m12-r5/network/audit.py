"""Independent CPU audit of the standalone Optdigits training stream."""

from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import struct
import sys

import mlp as p


def check(ok, message):
    if not ok:
        raise ValueError(message)


def word(x):
    return int.from_bytes(struct.pack(">f", float(x)), "big")


def inputs(initial):
    for ext, digest in (
        ("tra", "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd"),
        ("tes", "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8"),
    ):
        check(hashlib.sha256((p.DATA / f"optdigits.{ext}").read_bytes()).hexdigest() == digest,
              "Optdigits source changed")
    check(len(p.ALL_TRAIN) == 3823 and len(p.ALL_TEST) == 1797, "data size")
    check(p.TRAIN_IDS == (0, 11, 5, 14, 3, 6, 4, 2, 9, 12) and p.TEST_IDS == tuple(range(20)),
          "example selection")
    check(not {x for x, _ in p.ALL_TRAIN}.intersection(x for x, _ in p.ALL_TEST), "data overlap")
    expected = {3260: word(1/160)}
    for i, (row, label) in enumerate(p.TRAIN + p.HELDOUT):
        check(label == i % 10, "class order")
        for j, v in enumerate(row + (1,)):
            expected[65*i+j] = word(v)
        if i < 10:
            expected[3261+17*i+16] = word(1)
            for c in range(10):
                expected[1950+10*i+c] = word(int(c == label))
    for k, v in enumerate(p.INITIAL):
        expected[2050+k] = word(v)
    check(len(p.INITIAL) == 1210 and expected == initial, "unexpected initialized word")


def schedule(data):
    initial = data["initial"]
    inputs(initial)
    used, written, labels = set(), set(), set()
    tainted = set(range(650, 1950))
    count = terms = 0
    stores = {}
    for stage in data["train"]:
        label = stage["label"]
        check(stage["jobs"] and label not in labels, "empty or duplicate stage")
        labels.add(label)
        values, sources, new_taint = {}, set(), set()
        for cmd, expected in stage["jobs"]:
            check(0 <= cmd < 2**80 and 0 <= expected < 2**32, f"{label} width")
            a, b, d, g = (cmd >> shift & 4095 for shift in range(0, 48, 12))
            n, sa, sb, flags = (cmd >> shift & 255 for shift in range(48, 80, 8))
            check(n and flags in (0, 6, 8, 16), f"{label} opcode")
            check(d not in values, f"{label} duplicate destination")
            values[d] = expected
            reads = {a + sa*i for i in range(n)} | {b + sb*i for i in range(n)}
            if flags & 16:
                reads.add(g)
            sources.update(reads)
            if flags & 2:
                reads.add(d)
            check(all(addr in initial or addr in written for addr in reads),
                  f"{label} uninitialized or out-of-range read")
            if reads & tainted:
                new_taint.add(d)
                check("_heldout" in label, f"{label} held-out dependency")
            used.update(reads - written)
            count += 1
            terms += n
        check(not sources.intersection(values), f"{label} data hazard")
        written.update(values)
        tainted = tainted.difference(values) | new_taint
        stores[label] = values
    check(used == set(initial), "unused inputs")
    check(set(initial) & written == set(range(2050, 3260)), "unexpected preloaded destination")
    check((len(labels), count, terms) == (66, 13064, 169340), "schedule changed")
    return stores, {"stages": len(labels), "descriptors": count, "terms": terms,
                    "initialized_words": len(initial), "destinations": len(written),
                    "max_address": max(set(initial) | written)}


def rounded(x, precision):
    """Round a dyadic fraction to a binary significand with ties to even."""
    shift = abs(x.numerator).bit_length() - precision
    if shift <= 0:
        return x
    step = 1 << shift
    return F(round(F(x.numerator, step)) * step, x.denominator)


def dot(a, b, seed=F(0)):
    for x, y in zip(a, b, strict=True):
        seed = rounded(seed + rounded(x, 8)*rounded(y, 8), 24)
    return seed


def tensor_checks(stores):
    """Reconstruct all stores without decoding descriptors or tiling the update math."""
    labels = iter(stores)
    theta = list(map(F, p.INITIAL))
    rate = rounded(F.from_float(struct.unpack(">f", struct.pack(">f", 1/160))[0]), 8)
    changed = []

    def verify(label, addresses, values):
        check(next(labels) == label, f"incorrect stage order for {label}")
        expected = {d: word(v) for d, v in zip(addresses, values, strict=True)}
        check(expected == stores[label], f"{label} tensor mismatch")

    def forward(prefix, samples):
        x = [[F(v) for v in row] + [1] for row, _ in samples]
        w1 = [theta[65*h:65*h+65] for h in range(16)]
        w2 = [theta[1040+17*c:1040+17*c+17] for c in range(10)]
        hidden = [[max(0, dot(row, w)) for w in w1] + [1] for row in x]
        scores = [[dot(row, w) for w in w2] for row in hidden]
        verify(prefix + "_relu", (3261+i*17+h for i in range(10) for h in range(16)),
               (v for row in hidden for v in row[:-1]))
        verify(prefix + "_score", range(3431, 3531), (v for row in scores for v in row))
        return x, hidden, scores, w2

    for tile in range(2):
        forward(f"pre_heldout{tile}", p.HELDOUT[tile*10:tile*10+10])
    for step in range(4):
        prefix = f"s{step:02d}"
        x, hidden, scores, w2 = forward(prefix, p.TRAIN)
        residual = [[rounded(s - int(c == y), 24) for c, s in enumerate(row)]
                    for row, (_, y) in zip(scores, p.TRAIN, strict=True)]
        r = [v for row in residual for v in row]
        verify(prefix + "_residual", range(3431, 3531), r)
        sse = dot(r, r)
        columns = list(zip(*w2))[:-1]
        delta = [[dot(row, col) if a > 0 else 0
                  for col, a in zip(columns, activations[:-1], strict=True)]
                 for row, activations in zip(residual, hidden, strict=True)]
        verify(prefix + "_sse_delta", [3933] + list(range(3531, 3691)),
               [sse] + [v for row in delta for v in row])
        gradient = [dot(d, j) for d in zip(*delta) for j in zip(*x)]
        gradient.extend(dot(r, a) for r in zip(*residual) for a in zip(*hidden))
        updated = [dot([-g], [rate], w) for g, w in zip(gradient, theta, strict=True)]
        for t in range(5):
            k = 242*t
            verify(f"{prefix}_gradients{t}", range(3691, 3933), gradient[k:k+242])
            verify(f"{prefix}_sgd{t}", range(2050+k, 2292+k), updated[k:k+242])
        changed.append(sum(w != v for w, v in zip(theta, updated, strict=True)))
        theta = updated
    forward("post_train", p.TRAIN)
    for tile in range(2):
        forward(f"post_heldout{tile}", p.HELDOUT[tile*10:tile*10+10])
    check(next(labels, None) is None, "trailing jobs")
    check(list(map(word, theta)) == p.parameters(stores), "final parameter extraction")
    return changed


def evidence():
    data = p.build()
    stores, stream = schedule(data)
    changed = tensor_checks(stores)
    metrics = p.score(stores)
    zeros = [j for j, col in enumerate(zip(*(row for row, _ in p.TRAIN))) if not any(col)]
    unchanged = {65*h+j for j in zeros for h in range(16)}
    before = list(map(word, p.INITIAL))
    for step in range(4):
        after = p.parameters(stores, step)
        check({k for k in range(1210) if before[k] == after[k]} == unchanged,
              "unchanged parameters differ from zero-column weights")
        before = after
    check(metrics["final"]["train"]["loss"] < metrics["initial"]["train"]["loss"],
          "training loss did not decrease")
    label = "post_heldout0_score"
    altered = {**stores, label: {**stores[label], 3431: word(-16), 3432: word(16)}}
    check(p.score(altered)["final"]["heldout"]["loss"] != metrics["final"]["heldout"]["loss"],
          "metrics ignored captured scores")
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {"scope": "CPU references only. The full test split is evaluated on CPU.",
            "stream_sha256": hashlib.sha256(canonical).hexdigest(),
            "stream": stream, "train_ids": p.TRAIN_IDS, "heldout_ids": p.TEST_IDS,
            "zero_input_columns": zeros, "changed_per_update": changed,
            "training": metrics, "full_test": p.full_test(stores)}


def main():
    if sys.argv[1:] not in ([], ["--write"]):
        raise SystemExit("usage: python -B -S network/audit.py [--write]")
    path = Path(__file__).resolve().with_name("results.json")
    raw = (json.dumps(evidence(), indent=2, allow_nan=False) + "\n").encode("ascii")
    if sys.argv[1:] == ["--write"]:
        path.write_bytes(raw)
    check(path.read_bytes() == raw, "stale results.json")
    print("Optdigits MLP verified. 13,064 store words, 4 updates, 1,797 CPU test examples.")


if __name__ == "__main__":
    main()
