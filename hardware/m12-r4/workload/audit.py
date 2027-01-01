"""Recompute CPU evidence and audit R4 workload streams. No HDL execution here."""

from fractions import Fraction
import hashlib
import json
from pathlib import Path
import struct
import sys

import program as p

HERE = Path(__file__).resolve().parent


def check(ok, message):
    if not ok:
        raise ValueError(message)


def quantize(x, precision):
    """Round an exact dyadic rational to a binary significand, nearest even."""
    if not x or not precision:
        return x
    shift = abs(x.numerator).bit_length() - precision
    if shift <= 0:
        return x
    step = 1 << shift
    return Fraction(round(Fraction(x.numerator, step)) * step, x.denominator)


def network(theta, precision):
    """Tensor reference independent of descriptor encoding and SRAM placement.

    precision 8 models rounded operands with fused FP32 accumulation.
    precision 24 uses separate FP32 multiply and add. Zero selects exact math.
    """
    as_operand = lambda x: quantize(x, precision)
    as_acc = lambda x: quantize(x, 24 if precision else 0)

    def dot(left, right, seed=Fraction(0)):
        total = seed
        for a, b in zip(left, right, strict=True):
            # Two 8-bit significands multiply exactly at 24-bit precision.
            product = as_acc(as_operand(a) * as_operand(b))
            total = as_acc(total + product)
        return total

    x = [[Fraction(a), Fraction(b), Fraction(1)] for a, b, _ in p.SAMPLES]
    w1 = [theta[3*h:3*h+3] for h in range(p.H)]
    w2 = theta[3*p.H:]
    hidden = [[max(0, dot(row, w)) for w in w1] + [1] for row in x]
    score = [dot(row, w2) for row in hidden]
    residual = [as_acc(y - t) for y, (_, _, t) in zip(score, p.SAMPLES, strict=True)]
    sse = dot(residual, residual)
    delta = [[dot([r], [w]) if active > 0 else 0 for w, active in zip(w2[:-1], row[:-1])]
             for r, row in zip(residual, hidden)]
    g1 = [dot(col, e) for e in zip(*delta) for col in zip(*x)]
    g2 = [dot(col, residual) for col in zip(*hidden)]
    gradient = g1 + g2
    update = [dot([-g], [Fraction(p.LR) / p.N], w)
              for w, g in zip(theta, gradient, strict=True)]
    return dict(relu=[a for row in hidden for a in row[:-1]],
                score=score, residual=residual,
                sse_delta=[sse] + [a for row in delta for a in row],
                gradients=gradient, sgd=update)


def finite_differences(theta):
    # Independent loss-only implementation, no quantization or derivative gates.
    def loss(v):
        total = 0
        for a, b, t in p.SAMPLES:
            y = v[-1]
            for h in range(p.H):
                u, w, bias = v[3*h:3*h+3]
                y += max(0, a*u + b*w + bias) * v[3*p.H+h]
            total += (y-t)**2
        return total / (2*p.N)

    epsilon = 2**-14
    grad = network(theta, 0)["gradients"]
    gap = min(abs(a*theta[i] + b*theta[i+1] + theta[i+2])
              for a, b, _ in p.SAMPLES for i in range(0, 3*p.H, 3))
    check(gap > epsilon, "difference crosses a ReLU boundary")
    errors = []
    for k, g in enumerate(grad):
        plus, minus = list(map(float, theta)), list(map(float, theta))
        plus[k] += epsilon
        minus[k] -= epsilon
        estimate = (loss(plus) - loss(minus)) / (2 * epsilon)
        errors.append(abs(estimate - float(g / p.N)))
    check(max(errors) < 1e-8, "central gradient check")
    return {"parameters": len(grad), "epsilon": epsilon,
            "min_abs_preactivation": float(gap), "max_abs_error": max(errors)}


def stream_checks(data):
    initial = data["initial"]
    check(all(0 <= addr < 4096 and 0 <= val < 2**32 for addr, val in initial.items()),
          "initial image out of range")
    summary = {}
    for key, lo in (("train", 0), ("infer", 2048)):
        initialized = {addr for addr in initial if lo <= addr < lo + 2048}
        written, used, labels = set(), set(), set()
        count = terms = 0
        for stage in data[key]:
            label = stage["label"]
            check(stage["jobs"] and label not in labels, "empty or duplicate stage")
            labels.add(label)
            dests, sources = set(), set()
            for cmd, word in stage["jobs"]:
                check(0 <= cmd < 2**80 and 0 <= word < 2**32, f"{label} width")
                a, b, d, g = (cmd >> shift & 4095 for shift in range(0, 48, 12))
                n, sa, sb, flags = (cmd >> shift & 255 for shift in range(48, 80, 8))
                check(n and (flags == 1 if lo else (flags & ~30) == 0), f"{label} opcode")
                check(lo <= d < lo + 2048 and d not in dests, f"{label} destination")
                dests.add(d)
                reads = {a + sa*i for i in range(n)} | {b + sb*i for i in range(n)}
                if flags & 16:
                    reads.add(g)
                sources.update(reads)
                if flags & 2:
                    reads.add(d)
                check(all(addr in initialized or addr in written for addr in reads),
                      f"{label} read before write or partition crossing")
                used.update(reads - written)
                count += 1
                terms += n
            check(not sources & dests, f"{label} data hazard")
            written.update(dests)
        check(used == initialized, f"{key} unused or preloaded output")
        check(initialized & written == (set(range(64, 89)) if not lo else set()),
              "only weights and biases can be seeded from the image")
        summary[key] = {"stages": len(labels), "descriptors": count, "terms": terms,
                        "initialized_words": len(initialized), "destinations": len(written)}
    return summary


def train_checks(data):
    train = iter(data["train"])
    trace = p.trace_map()["train"]
    theta = list(map(Fraction, p.weights()))
    fd = finite_differences(theta)
    fp = theta
    curves = []
    for step, names in enumerate(trace["steps"]):
        bf_result, fp_result = network(theta, 8), network(fp, 24)
        for key in ("relu", "score", "residual", "sse_delta", "gradients", "sgd"):
            stage = next(train)
            label = f"s{step:02d}_{key}"
            check(stage["label"] == label, f"wrong stage {label}")
            expected = bf_result[key]
            if key == "sse_delta" and step == p.STEPS:
                expected = expected[:1]
            actual = [v for _, v in stage["jobs"]]
            words = [int.from_bytes(struct.pack(">f", float(x)), "big") for x in expected]
            check(words == actual, f"{label} tensor mismatch")
            dst = [cmd >> 24 & 4095 for cmd, _ in stage["jobs"]]
            if key == "score":
                check(dst == trace["score"] and names["score_stage"] == label, "score map")
            if key == "sse_delta":
                check(dst[0] == trace["sse"] and names["sse_stage"] == label, "loss map")
                if step == p.STEPS:
                    break
            if key == "sgd":
                params = trace["parameters"]
                addresses = [a for row, b in zip(params["w1"], params["b1"]) for a in row + [b]]
                addresses += params["w2"] + [params["b2"]]
                check(dst == addresses and names["update_stage"] == label, "SGD map")
        row = {"step": step}
        for name, result in (("bf16", bf_result), ("fp32", fp_result)):
            loss = float(result["sse_delta"][0] / (2 * p.N))
            hits = sum((s > 0) == (t > 0) for s, t in zip(result["score"], trace["targets"]))
            row[name] = {"loss": loss, "correct": hits, "accuracy": hits / p.N}
        row["max_abs_score_gap"] = float(max(abs(a-b) for a, b in
                                             zip(bf_result["score"], fp_result["score"])))
        curves.append(row)
        if step < p.STEPS:
            theta, fp = bf_result["sgd"], fp_result["sgd"]
    check(next(train, None) is None, "trailing jobs")
    check(all(curves[-1][k]["loss"] < curves[0][k]["loss"] and
              curves[-1][k]["correct"] == p.N for k in ("bf16", "fp32")), "learning check")
    check(all(a != b for a, b in zip(theta, p.weights())), "unchanged parameter")
    return {"samples": p.N, "sgd_updates": p.STEPS, "learning_rate": p.LR,
            "initial_finite_differences": fd, "curve": curves,
            "max_abs_final_parameter_gap": float(max(abs(a-b) for a, b in zip(theta, fp))),
            "final_parameters_bf16_path": list(map(float, theta)),
            "final_parameters_fp32_path": list(map(float, fp))}


def infer_checks(data):
    templates, examples = p.digits()
    trace = p.trace_map()["infer"]
    stages = data["infer"]
    check(len(stages) == 1 and stages[0]["label"] == trace["stage"], "inference map")
    jobs = iter(stages[0]["jobs"])
    hits, ties, mistakes = 0, 0, []
    seen = set()
    for i, (pixels, target) in enumerate(examples):
        pattern = tuple(1 if v > 0 else -1 for v in pixels)
        check(pattern not in seen and list(pattern) not in templates, "held-out collision")
        seen.add(pattern)
        check(target == trace["targets"][i], "target map")
        scores = [sum(x*w for x, w in zip(pixels, template, strict=True))
                  for template in templates]
        for c, s in enumerate(scores):
            cmd, word = next(jobs)
            check(s & 0xffffffff == word, f"logit mismatch {i}/{c}")
            check(cmd >> 24 & 4095 == trace["logits"][i][c], "logit map")
        pred = scores.index(max(scores))
        hits += pred == target
        ties += scores.count(scores[pred]) > 1
        if pred != target:
            mistakes.append({"sample": i, "target": target, "prediction": pred})
    check(next(jobs, None) is None and hits >= 50, "digit workload")
    return {"samples": len(examples), "classes": len(templates),
            "correct": hits, "accuracy": hits / len(examples), "ties": ties,
            "errors": mistakes, "int8_products_including_padding": len(examples)*10*36}


def evidence():
    data = p.build()
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {"scope": "CPU reference only. RTL store checks are separate.",
            "stream_sha256": hashlib.sha256(canonical).hexdigest(),
            "streams": stream_checks(data), "training": train_checks(data),
            "inference": infer_checks(data)}


def main():
    if sys.argv[1:] not in ([], ["--write"]):
        raise SystemExit("usage: python -B -S workload/audit.py [--write]")
    results = evidence()
    for name, obj in (("results.json", results), ("trace_map.json", p.trace_map())):
        path = HERE / name
        raw = (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode("ascii")
        if sys.argv[1:] == ["--write"]:
            path.write_bytes(raw)
        check(path.read_bytes() == raw, f"stale {name}")
    print("Workload CPU checks passed. Both streams and all expected words reproduced.")


if __name__ == "__main__":
    main()
