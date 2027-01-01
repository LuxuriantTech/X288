"""Independent, standard-library CPU replay of all 1,797 held-out input rows."""
from hashlib import sha256
import json
from struct import pack
import run


def rowscore(features, first, second, bias):
    # With integer pixels and signs, the biased hidden sum is exact in FP32.
    # A row's dot product equals the sum of its inputs minus twice their
    # sum at the negative coefficients, plus the hidden bias.
    total = sum(features)
    score = list(bias)
    for (negative, offset), output in zip(first, second, strict=True):
        activation = offset + total - 2*sum(features[k] for k in negative)
        if activation <= 0:
            continue
        activation = run.round_operand(activation)
        for j, v in enumerate(output):
            score[j] = run.f32(score[j] + activation*v)
    return score


def evaluate():
    fit = json.loads((run.P/"fit.json").read_bytes())
    first = [(tuple(k for k, s in enumerate(row[:-1]) if s < 0), row[-1])
             for row in run.hidden()]
    output = fit["output"]
    bias = [row[-1] for row in output]
    second = [tuple(map(run.round_operand, v)) for v in zip(*(row[:-1] for row in output), strict=True)]
    examples = run.infer.dataset(run.infer.TEST)
    result = sha256()
    correct = ties = 0
    for pixels, label in examples:
        scores = rowscore(tuple(p-4 for p in pixels), first, second, bias)
        result.update(pack("<10f", *scores))
        top = max(scores)
        correct += scores.index(top) == label
        ties += scores.count(top) > 1
    summary = fit["cpu"]
    run.need((correct, len(examples), ties, result.hexdigest()) ==
             (summary["correct"], summary["samples"], summary["ties"], summary["scores_sha256"]),
             "streamed model CPU score drift")
    print("Full split on CPU", correct, "of", len(examples), "correct and all score words matched.")


if __name__ == "__main__":
    evaluate()
