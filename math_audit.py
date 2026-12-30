"""Audit one saved W12 arithmetic run and score all three routes offline."""

import argparse
import json
from pathlib import Path

import challenges
from controller import Controller
from math_bench import CAPACITY, LIMIT, MODES, totals
from math_mode import answer


PROMPTS = "bf7e14031e8969cfc976f7ffa4df567ee8676b46d29b10289e8ec468bf31dd64"
REVISIONS = {
    "0.6B": "c1899de289a04d12100db370d81485cdf75e47ca",
    "1.7B": "70d244cc86ccca08cf5af4e1e306ecf908b1ad5e",
    "4B": "1cfa9a7208912126459214e8b04321603b3df60c",
}
EOS = (151643, 151645)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fields(obj, names, context):
    require(type(obj) is dict and obj.keys() == set(names), f"{context} fields")


def token_list(ids, low, high):
    return (
        type(ids) is list
        and low <= len(ids) <= high
        and all(type(i) is int and 0 <= i < 151936 for i in ids)
    )


def check_sample(sample, context):
    fields(sample, "prefix ids eos text prefill_us decode_us wall_us trace".split(), context)
    prefix, ids = sample["prefix"], sample["ids"]
    require(
        token_list(prefix, 4, CAPACITY - LIMIT - 6) and prefix[0] == 151644, f"{context} prefix"
    )
    require(token_list(ids, 1, LIMIT), f"{context} IDs")
    eos = ids[-1] in EOS
    require(
        sample["eos"] is eos and (eos or len(ids) == LIMIT) and not any(i in EOS for i in ids[:-1]),
        f"{context} termination",
    )
    require(type(sample["text"]) is str and (len(ids) > 1 or not sample["text"]), f"{context} text")
    p, d, w = (sample[k] for k in ("prefill_us", "decode_us", "wall_us"))
    require(
        all(type(v) in (int, float) and 0 <= v < 1e15 for v in (p, d, w))
        and p > 0
        and w + 0.001 >= p + d
        and (len(ids) == 1 or d > 0),
        f"{context} timing",
    )
    require(type(sample["trace"]) is list, f"{context} trace")
    emitted = 1
    policy = Controller()
    for step in sample["trace"]:
        require(
            type(step) is list and len(step) == 3 and all(type(v) is int for v in step),
            f"{context} trace step",
        )
        width, committed, overlap = step
        require(
            emitted < len(ids)
            and width == policy.choose(LIMIT - emitted)
            and 1 <= committed <= min(width, len(ids) - emitted),
            f"{context} dispatch",
        )
        policy.observe(width, committed, overlap)
        emitted += committed
    require(emitted == len(ids), f"{context} incomplete trace")


def summarize(raw):
    """Score saved text. Tokenizer-dependent checks are a separate verification step."""
    fields(
        raw,
        "model revision device bits capacity limit method prompts_sha256 rows totals".split(),
        "run",
    )
    model = raw["model"]
    require(
        type(model) is str and model in REVISIONS and raw["revision"] == REVISIONS[model],
        "Unexpected model revision",
    )
    require(type(raw["device"]) is str and raw["device"].strip(), "Missing GPU name")
    require(
        raw["prompts_sha256"] == PROMPTS
        and raw["method"] == "adaptive"
        and all(
            type(raw[k]) is int and raw[k] == v
            for k, v in (("bits", 12), ("capacity", CAPACITY), ("limit", LIMIT))
        ),
        "Unexpected benchmark settings or prompts",
    )
    expected = {q["id"]: q["expected"] for q in challenges.cases() if q["category"] == "Math"}
    rows = raw["rows"]
    require(len(expected) == 64, "Expected 64 math cases")
    fields(rows, expected, "cases")
    correct = {mode: set() for mode in MODES}
    invalid = 0
    for key, target in expected.items():
        fields(rows[key], MODES, key)
        for mode in MODES:
            sample = rows[key][mode]
            check_sample(sample, f"{key} {mode}")
            if mode == "assisted":
                value = answer(sample["text"]) if sample["eos"] else None
                invalid += value is None
            else:
                value = sample["text"].strip()
            if value == target:
                correct[mode].add(key)
    counts = totals(rows)
    fields(raw["totals"], MODES, "totals")
    for mode, derived in counts.items():
        reported = raw["totals"][mode]
        fields(reported, derived, f"{mode} totals")
        require(
            all(type(reported[k]) is type(v) and reported[k] == v for k, v in derived.items()),
            f"{mode} inconsistent totals",
        )
    return dict(
        model=model,
        cases=len(rows),
        **{m: len(correct[m]) for m in MODES},
        invalid=invalid,
        gained=len(correct["assisted"] - correct["plain"]),
        lost=len(correct["plain"] - correct["assisted"]),
        totals=counts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.result.read_bytes())), indent=2, allow_nan=False))
