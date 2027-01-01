"""Compare the R7 integer block with an independent, unrounded binary64 block."""

import argparse
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "model"))
import block

SEEDS = (288, 1207, 4711, *range(1, 30))
SCALES = dict(n1=32, q=32, k=32, v=32, scores=16, prob=127, ctx=32,
              proj=16, r1=16, n2=32, up=32, act=32, down=16, y=16)
RESULTS = HERE / "results.json"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def rows(values, width):
    return [values[i:i + width] for i in range(0, len(values), width)]


def dot(x, y):
    return math.fsum(a * b for a, b in zip(x, y, strict=True))


def rms_norm(x):
    rms = math.sqrt(dot(x, x) / len(x) + 1 / 256)
    return [v / rms for v in x]


def reference(data):
    """Compute real-valued stages without using any integer block helpers."""
    x = rows([v / 16 for v in data["x"]], 32)

    def linear(inputs, key):
        weights = rows([v / 16 for v in data[key]], len(inputs[0]))
        return [[dot(token, output) for output in weights] for token in inputs]

    def add(a, b):
        return [[u + v for u, v in zip(l, r, strict=True)]
                for l, r in zip(a, b, strict=True)]

    n1 = list(map(rms_norm, x))
    q, k, v = [linear(n1, key) for key in ("wq", "wk", "wv")]
    scores, prob, ctx = [], [], []
    for t, query in enumerate(q):
        joined = []
        for start in range(0, 32, 8):
            head = slice(start, start + 8)
            logits = [dot(query[head], key[head]) / math.sqrt(8) for key in k]
            scores.append(logits)
            valid = logits[:t + 1]
            peak = max(valid)
            numerators = [math.exp(z - peak) for z in valid]
            denominator = math.fsum(numerators)
            p = [z / denominator for z in numerators] + [0.0] * (7 - t)
            prob.append(p)
            joined.extend(dot(p, [value[c] for value in v])
                          for c in range(start, start + 8))
        ctx.append(joined)
    proj = linear(ctx, "wo")
    r1 = add(x, proj)
    n2 = list(map(rms_norm, r1))
    up = linear(n2, "w1")
    act = [[max(0.0, value) for value in token] for token in up]
    down = linear(act, "w2")
    stages = dict(n1=n1, q=q, k=k, v=v, scores=scores, prob=prob, ctx=ctx,
                  proj=proj, r1=r1, n2=n2, up=up, act=act, down=down, y=add(r1, down))
    return {key: [v for row in matrix for v in row] for key, matrix in stages.items()}


def metrics(a, b):
    norm = math.sqrt(dot(a, a)) * math.sqrt(dot(b, b))
    errors = [abs(u - v) for u, v in zip(a, b, strict=True)]
    return dict(cosine=dot(a, b) / norm if norm else None,
                mae=math.fsum(errors) / len(errors), max_abs=max(errors))


def summarize(samples):
    defined = {s: m["cosine"] for s, m in samples.items() if m["cosine"] is not None}
    worst = min(defined, key=defined.get) if defined else None
    worst_mae = max(samples, key=lambda s: samples[s]["mae"])
    worst_abs = max(samples, key=lambda s: samples[s]["max_abs"])
    return dict(cosine_defined=len(defined),
                cosine_mean=math.fsum(defined.values()) / len(defined) if defined else None,
                cosine_min=defined.get(worst), cosine_min_seed=worst,
                mae_mean=math.fsum(m["mae"] for m in samples.values()) / len(samples),
                mae_max=samples[worst_mae]["mae"], mae_max_seed=worst_mae,
                max_abs=samples[worst_abs]["max_abs"], max_abs_seed=worst_abs)


def check_prefixes(seed, data, quant, fp):
    for cut in range(1, 8):
        prefix = 32 * cut
        replacement = [-v if v else 1 for v in data["x"][prefix:]]
        changed = dict(data, x=data["x"][:prefix] + replacement)
        for before, after in ((quant, block.forward(changed)), (fp, reference(changed))):
            for key in SCALES:
                if key == "scores":  # Raw logits retain future keys.
                    continue
                count = cut * len(before[key]) // 8
                require(before[key][:count] == after[key][:count],
                        f"seed {seed}, prefix {cut}, noncausal {key}")


def evaluate():
    by_stage = {name: {} for name in SCALES}
    totals, fp_errors, masked = [], [], 0
    visible = {}
    for seed in SEEDS:
        data = block.inputs(seed)
        fp = reference(data)
        quant = block.forward(data)
        for key, scale in SCALES.items():
            n = 512 if key in ("up", "act") else 256
            require(len(quant[key]) == len(fp[key]) == n and
                    all(type(v) is int for v in quant[key]), f"seed {seed}, malformed {key}")
            by_stage[key][seed] = metrics([v / scale for v in quant[key]], fp[key])
        real_prob, approx_prob = [], []
        for i, (q, f) in enumerate(zip(rows(quant["prob"], 8), rows(fp["prob"], 8), strict=True)):
            t = i // 4
            require(all(0 <= v <= 127 for v in q) and all(0 <= v <= 1 for v in f),
                    f"seed {seed}, probability outside range at row {i}")
            require(not any(q[t + 1:]) and not any(f[t + 1:]),
                    f"seed {seed}, masked probability at row {i}")
            masked += 7 - t
            require(abs(sum(q) - 127) <= (t + 1) // 2,
                    f"seed {seed}, probability sum outside rounding bound at row {i}")
            real_prob.extend(f[:t + 1])
            approx_prob.extend(v / 127 for v in q[:t + 1])
            totals.append(sum(q))
            fp_errors.append(abs(math.fsum(f) - 1))
        visible[seed] = metrics(approx_prob, real_prob)
        check_prefixes(seed, data, quant, fp)
    require(max(fp_errors) <= 1e-14, "FP64 softmax did not normalize")
    stages = {k: summarize(v) for k, v in by_stage.items()}
    return dict(seeds=list(SEEDS), stages=stages,
                output_by_seed=[dict(seed=s, **m) for s, m in by_stage["y"].items()],
                attention=dict(rows=len(totals), masked_entries=masked, masked_nonzero=0,
                               visible_only=summarize(visible),
                               zero_sum_rows=totals.count(0), raw_min_sum=min(totals),
                               raw_max_sum=max(totals), raw_exact_127=totals.count(127),
                               max_sum_error=max(abs(v / 127 - 1) for v in totals),
                               fp64_max_sum_error=max(fp_errors)),
                prefix_tests_per_model=7 * len(SEEDS))


def compare(actual, expected, path="results"):
    require(type(expected) is type(actual), f"{path}: unexpected type")
    if isinstance(actual, dict):
        require(actual.keys() == expected.keys(), f"{path}: keys differ")
        for key in actual:
            compare(actual[key], expected[key], f"{path}.{key}")
    elif isinstance(actual, list):
        require(len(actual) == len(expected), f"{path}: lengths differ")
        for i, v in enumerate(actual):
            compare(v, expected[i], f"{path}[{i}]")
    elif isinstance(actual, float):
        require(math.isclose(actual, expected, abs_tol=1e-12, rel_tol=1e-12),
                f"{path}: {actual} differs from {expected}")
    else:
        require(actual == expected, f"{path}: {actual} differs from {expected}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="replace the saved measurements")
    args = parser.parse_args()
    measured = evaluate()
    if args.write:
        RESULTS.write_text(json.dumps(measured, indent=2, allow_nan=False) + "\n",
                           encoding="utf-8", newline="\n")
    compare(measured, json.loads(RESULTS.read_text(encoding="utf-8")))
    print("PASS: 32 seeds, 14 stages, 224 causal probes per model")
    print("Output:", measured["stages"]["y"])
    print("Attention:", measured["attention"])
