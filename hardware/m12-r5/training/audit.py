"""Offline R5 verification of the training stream and its CPU references."""

from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import struct
import sys

import train as t


def check(ok, message):
    if not ok:
        raise ValueError(message)


def word(x):
    return int.from_bytes(struct.pack(">f", float(x)), "big")


def check_inputs(initial):
    expected = {1337: word(0.75/8)}
    unique = set()
    for offset, samples in ((0, t.TRAIN), (32, t.HELDOUT)):
        counts = {}
        for i, (x, y) in enumerate(samples):
            check(len(x) == 16 and x not in unique and y in (-1, 1), "duplicate or invalid sample")
            unique.add(x)
            check((tuple(-v for v in x), y) in samples, "missing contrast pair")
            stripe = {j for j, v in enumerate(x) if abs(v) > 0.5}
            line = min(stripe) if y == -1 else min(stripe)//4
            check(stripe == {4*j+line if y == -1 else 4*line+j for j in range(4)}, "label")
            sign = 1 if x[min(stripe)] > 0 else -1
            counts[y, line, sign] = counts.get((y, line, sign), 0) + 1
            for j, v in enumerate(x):
                noise = (sign*v - (0.75 if j in stripe else -0.25))*64
                check(noise.is_integer() and abs(noise) <= 8, "noise")
            for j, v in enumerate(x + (1,)):
                expected[17*(offset+i)+j] = word(v)
            if not offset:
                expected[1088+i] = word(y)
        check(len(counts) == 16 and set(counts.values()) == {2}, "split balance")
    check(len(unique) == 64, "split size")
    for k, v in enumerate(t.weights()):
        expected[1120+k] = word(v)
    for i in range(16):
        expected[1338+i*13+12] = word(1)
    check(expected == initial, "unexpected initialized word or missing input")


def stream_checks(data):
    initial = data["initial"]
    check_inputs(initial)
    used, written, labels = set(), set(), set()
    # Follow held-out feature dependencies across scratch reuse and seeded updates.
    tainted = set(range(544, 1088))
    count = terms = 0
    for stage in data["train"]:
        label = stage["label"]
        check(stage["jobs"] and label not in labels, "empty or duplicate stage")
        labels.add(label)
        dests, sources, new_taint = set(), set(), set()
        for cmd, expected in stage["jobs"]:
            check(0 <= cmd < 2**80 and 0 <= expected < 2**32, f"{label} width")
            a, b, d, g = (cmd >> shift & 4095 for shift in range(0, 48, 12))
            n, sa, sb, flags = (cmd >> shift & 255 for shift in range(48, 80, 8))
            check(n and flags in (0, 6, 8, 16), f"{label} opcode")
            check(d < 2048 and d not in dests, f"{label} destination")
            dests.add(d)
            reads = {a + sa*i for i in range(n)} | {b + sb*i for i in range(n)}
            if flags & 16:
                reads.add(g)
            sources.update(reads)
            if flags & 2:
                reads.add(d)
            check(all(addr in initial or addr in written for addr in reads),
                  f"{label} read before write or partition crossing")
            if reads & tainted:
                new_taint.add(d)
                check("_heldout" in label, f"{label} held-out dependency")
            used.update(reads - written)
            count += 1
            terms += n
        check(not sources & dests, f"{label} data hazard")
        written.update(dests)
        tainted = (tainted - dests) | new_taint
    check(used == set(initial), "unused inputs")
    check(set(initial) & written == set(range(1120, 1337)), "unexpected preloaded destination")
    check((len(labels), count, terms) == (64, 6808, 58184), "schedule changed")
    return {"stages": len(labels), "descriptors": count, "terms": terms,
            "initialized_words": len(initial), "destinations": len(written),
            "max_address": max(set(initial) | written)}


def rounded(x, precision):
    """Round a dyadic number to precision significant bits with ties to even."""
    shift = abs(x.numerator).bit_length() - precision
    if not precision or shift <= 0:
        return x
    step = 1 << shift
    return F(round(F(x.numerator, step)) * step, x.denominator)


def network(theta, samples, precision, backward):
    """Exact dyadic tensor computation with explicit rounding at each operation."""
    def dot(left, right, seed=F(0)):
        total = seed
        for a, b in zip(left, right, strict=True):
            product = rounded(a, precision) * rounded(b, precision)
            if precision == 24:
                product = rounded(product, 24)
            total = rounded(total + product, 24 if precision else 0)
        return total

    x = [[F(v) for v in row] + [1] for row, _ in samples]
    w1 = [theta[17*h:17*h+17] for h in range(12)]
    w2 = theta[204:]
    hidden = [[max(0, dot(row, w)) for w in w1] + [1] for row in x]
    scores = [dot(row, w2) for row in hidden]
    result = {"relu": [a for row in hidden for a in row[:-1]], "score": scores}
    if not backward:
        return result
    residual = [rounded(y - target, 24 if precision else 0)
                for y, (_, target) in zip(scores, samples, strict=True)]
    sse = dot(residual, residual)
    delta = [[dot([r], [w]) if active > 0 else 0
              for w, active in zip(w2[:-1], row[:-1], strict=True)]
             for r, row in zip(residual, hidden, strict=True)]
    g1 = [dot(col, e) for e in zip(*delta) for col in zip(*x)]
    g2 = [dot(col, residual) for col in zip(*hidden)]
    gradient = g1 + g2
    update = [dot([-g], [F(3, 32)], w) for w, g in zip(theta, gradient, strict=True)]
    result.update(residual=residual, sse_delta=[sse] + [a for row in delta for a in row],
                  gradients=gradient, sgd=update)
    return result


def finite_differences():
    """Unquantized half-MSE, evaluated with integers on the full training split."""
    scale = 2**14
    theta = [F(v) for v in t.weights()]
    params = [int(v*scale) for v in theta]
    x = [[int(v*64) for v in row] + [64] for row, _ in t.TRAIN]

    def affine(row, h):
        return sum(row[j] * params[17*h+j] for j in range(17))

    gap = min(abs(affine(row, h)) for row in x for h in range(12))
    check(gap > 64, "ReLU branch may change")
    denominator = 64 * scale * scale

    def loss():
        total = 0
        for row, (_, target) in zip(x, t.TRAIN, strict=True):
            out = params[-1] * 64 * scale
            for h in range(12):
                out += max(0, affine(row, h)) * params[204+h]
            total += (out - target*denominator)**2
        return F(total, 2 * len(x) * denominator**2)

    errors = []
    analytic = network(theta, t.TRAIN, 0, True)["gradients"]
    for k, derivative in enumerate(analytic):
        params[k] += 1
        plus = loss()
        params[k] -= 2
        minus = loss()
        params[k] += 1
        estimate = (plus - minus) * scale / 2
        errors.append(abs(estimate - derivative / len(x)))
    check(len(errors) == 217 and max(errors) == 0, "central gradient check")
    return {"parameters": len(errors), "epsilon": 1 / scale,
            "min_abs_preactivation": gap / (64 * scale), "max_abs_error": float(max(errors))}


def references(data):
    stages = iter(data["train"])
    bf, fp = {}, {}
    theta = other = list(map(F, t.weights()))

    def consume(prefix, samples, backward):
        count = len(samples)
        destinations = {
            "relu": [1338+13*i+h for i in range(count) for h in range(12)],
            "score": list(range(1546, 1546+count)),
            "residual": list(range(1546, 1546+count)),
            "sse_delta": [1875] + list(range(1562, 1658)),
            "gradients": list(range(1658, 1875)),
            "sgd": list(range(1120, 1337)),
        }
        mixed = network(theta, samples, 8, backward)
        single = network(other, samples, 24, backward)
        for key in mixed:
            stage = next(stages)
            label = prefix + "_" + key
            check(stage["label"] == label, f"wrong stage {label}")
            observed = {cmd >> 24 & 4095: v for cmd, v in stage["jobs"]}
            for stores, values in ((bf, mixed), (fp, single)):
                pairs = zip(destinations[key], values[key], strict=True)
                stores[label] = {d: word(v) for d, v in pairs}
            check(observed == bf[label], f"{label} tensor mismatch")
        if backward:
            return mixed["sgd"], single["sgd"]

    def evaluate(prefix):
        for split, samples in (("train", t.TRAIN), ("heldout", t.HELDOUT)):
            for tile in range(2):
                consume(f"{prefix}_{split}{tile}", samples[tile*16:tile*16+16], False)

    evaluate("pre")
    for step in range(8):
        start = (step % 4) * 8
        theta, other = consume(f"s{step:02d}", t.TRAIN[start:start+8], True)
    evaluate("post")
    check(next(stages, None) is None, "trailing jobs")
    metrics = {"bf16": t.score(bf), "fp32": t.score(fp)}
    for path in metrics.values():
        for split in ("train", "heldout"):
            before, after = path["initial"][split], path["final"][split]
            check(after["correct"] > before["correct"] and after["loss"] < before["loss"],
                  f"{split} learning check")
        check(path["changed_parameters"] == 217, "unchanged parameter")
    # Prove the reported endpoint comes from the supplied trace, including test scores.
    label = "post_heldout0_score"
    changed = {**bf, label: {**bf[label], 1546: word(8)}}
    altered = t.score(changed)
    check(altered["final"]["heldout"]["loss"] != metrics["bf16"]["final"]["heldout"]["loss"]
          and altered["final"]["train"] == metrics["bf16"]["final"]["train"], "score reduction")
    metrics["max_abs_final_parameter_gap"] = float(max(abs(a-b) for a, b in zip(theta, other)))
    metrics["max_abs_final_score_gap"] = max(
        abs(t.value(v) - t.value(fp[label][addr])) for label in bf
        if label.startswith("post_") and label.endswith("_score") for addr, v in bf[label].items())
    return metrics


def negative_checks(data):
    """Inject five isolated faults into copies. Require the intended rejection."""
    index = next(i for i, stage in enumerate(data["train"]) if stage["label"] == "s01_relu")
    stage = data["train"][index]
    cmd, v = stage["jobs"][0]
    for checker, fault, reason in (
        (references, (cmd, v ^ 1), "tensor mismatch"),
        (stream_checks, ((cmd & ~4095) | 544, v), "held-out dependency"),
        (stream_checks, ((cmd & ~4095) | 1338, v), "data hazard"),
        (stream_checks, ((cmd & ~4095) | 2048, v), "read before write or partition crossing"),
        (stream_checks, stage["jobs"][1], "destination"),
    ):
        stages = data["train"].copy()
        stages[index] = {**stage, "jobs": [fault] + stage["jobs"][1:]}
        try:
            checker({**data, "train": stages})
        except ValueError as exc:
            check(str(exc) == f"s01_relu {reason}", f"wrong rejection for {reason}")
        else:
            raise ValueError(f"undetected {reason}")


def evidence():
    data = t.build()
    negative_checks(data)
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {"scope": "CPU references only. RTL store checks are separate.",
            "stream_sha256": hashlib.sha256(canonical).hexdigest(),
            "stream": stream_checks(data), "training": references(data),
            "initial_finite_differences": finite_differences()}


def main():
    if sys.argv[1:] not in ([], ["--write"]):
        raise SystemExit("usage: python -B -S training/audit.py [--write]")
    path = Path(__file__).resolve().with_name("results.json")
    raw = (json.dumps(evidence(), indent=2, allow_nan=False) + "\n").encode("ascii")
    if sys.argv[1:] == ["--write"]:
        path.write_bytes(raw)
    check(path.read_bytes() == raw, "stale results.json")
    print("Training CPU checks passed. Reproduced 6,808 stores and checked 217 gradients.")


if __name__ == "__main__":
    main()
