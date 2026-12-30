"""Score matched, EOS-terminated arithmetic replies with a parser-only ablation."""

import argparse
import json
from pathlib import Path

import coach22
import holdout22
import math_mode
from arith22 import CAPACITY, LIMIT, MODES, prompt_hash, prompts, totals
from math_audit import REVISIONS, check_sample, fields, require


PROMPTS = "111dd333aef0e3ed2bc2aed608bdcecc93d04cd560bcdc367d6c8269eeb26c5e"


def summarize(raw):
    """Check run structure and dispatches, then score saved text without a tokenizer."""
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
        raw["prompts_sha256"] == PROMPTS == prompt_hash(list(prompts())),
        "Unexpected arithmetic prompts",
    )
    require(
        raw["method"] == "adaptive"
        and all(
            type(raw[k]) is int and raw[k] == v
            for k, v in (("bits", 12), ("capacity", CAPACITY), ("limit", LIMIT))
        ),
        "Unexpected benchmark settings",
    )

    expected = {q["id"]: q["expected"] for q in holdout22.cases() if q["category"] == "Math"}
    rows = raw["rows"]
    require(len(expected) == 64, "Expected 64 distinct math cases")
    fields(rows, expected, "cases")
    correct = {mode: set() for mode in MODES}
    invalid = dict.fromkeys(MODES, 0)
    parser_only = 0
    for key, target in expected.items():
        fields(rows[key], MODES, key)
        for mode, parse in (("previous", math_mode.answer), ("assisted", coach22.answer)):
            sample = rows[key][mode]
            check_sample(sample, f"{key} {mode}")
            value = parse(sample["text"]) if sample["eos"] else None
            if value is None:
                invalid[mode] += 1
            elif value == target:
                correct[mode].add(key)
            if mode == "previous" and sample["eos"]:
                parser_only += coach22.answer(sample["text"]) == target

    counts = totals(rows)
    fields(raw["totals"], MODES, "totals")
    for mode, derived in counts.items():
        reported = raw["totals"][mode]
        fields(reported, derived, f"{mode} totals")
        require(
            all(type(reported[k]) is type(v) and reported[k] == v for k, v in derived.items()),
            f"{mode} inconsistent totals",
        )
    old, new = correct["previous"], correct["assisted"]
    return dict(
        model=model,
        cases=len(rows),
        previous=len(old),
        assisted=len(new),
        parser_only=parser_only,
        invalid=invalid["assisted"],
        previous_invalid=invalid["previous"],
        gained=len(new - old),
        lost=len(old - new),
        totals=counts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.result.read_bytes())), indent=2, allow_nan=False))
