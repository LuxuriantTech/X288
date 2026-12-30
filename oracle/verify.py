"""Verify the bundled hashes and a complete local CPU replay without network access."""

import argparse
import json
from pathlib import Path

from build import ROOT, STEPS, VOCAB, digest, np


def verify(output):
    published = json.loads((ROOT / "records.json").read_bytes())
    summary = json.loads((ROOT / "summary.json").read_bytes())
    inputs = json.loads((output / "ref.json").read_bytes())
    actual = json.loads((output / "records.json").read_bytes())
    for path, key in (
        (ROOT / "prompts.json", "prompts_sha256"),
        (ROOT / "records.json", "records_sha256"),
        (output / "ref.json", "ref_sha256"),
    ):
        if digest(path) != summary[key]:
            raise ValueError(f"{path.name} differs from the published run")
    if len(inputs) != 12 or inputs.keys() != published.keys() or actual.keys() != published.keys():
        raise ValueError("Incomplete case list")
    matches, exact = 0, []
    for name, case in inputs.items():
        expected = published[name]
        if (
            case != {k: expected[k] for k in ("prefix", "targets")}
            or len(case["targets"]) != STEPS
            or len(expected["top1"]) != STEPS
            or len(case["prefix"]) != summary["prefix_lengths"][name]
        ):
            raise ValueError(f"Incorrect inputs for {name}")
        file = output / f"{name}.npy"
        logits = np.load(file, allow_pickle=False)
        if (
            logits.shape != (STEPS, VOCAB)
            or logits.dtype != np.dtype("<f4")
            or not logits.flags.c_contiguous
            or not np.isfinite(logits).all()
        ):
            raise ValueError(f"Invalid FP32 logits for {name}")
        winners = logits.argmax(axis=1).tolist()
        sha = digest(file)
        if actual[name] != dict(**case, top1=winners, logits_sha256=sha):
            raise ValueError(f"Local record inconsistent with {file.name}")
        matches += sum(x == y for x, y in zip(expected["top1"], winners))
        if sha == expected["logits_sha256"]:
            exact.append(name)
    print(
        json.dumps(
            dict(
                cases=len(inputs),
                identical_npy=len(exact),
                top1_matches=matches,
                predictions=len(inputs) * STEPS,
                logits=len(inputs) * STEPS * VOCAB,
            )
        )
    )
    if len(exact) != len(inputs) or matches != len(inputs) * STEPS:
        raise SystemExit("Local replay differs from published CPU bytes or top-1 decisions")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Local build.py result folder")
    verify(parser.parse_args().output)
