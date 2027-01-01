"""Audit the v2.5 D/E paired training campaign without importing PyTorch."""

import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from release24 import training_verify as prev

require, positive, digest = prev.require, prev.positive, prev.digest
ORDERS = ("DE", "ED", "ED", "DE")
SCHEMA = "x288-2.5.0-training"
TOLERANCE = 0.0001


def configuration(steps):
    config = prev.configuration(steps)
    del config["C"]
    config.update(
        E="D+batched-fp32-sdpa-validation+packed-audit+meta-reload",
        graph_width={"D": prev.GROUP, "E": prev.GROUP},
        scorer_tolerance=TOLERANCE,
    )
    return config


def near_target(value):
    return any(abs(value - float(key)) <= TOLERANCE for key in prev.THRESHOLDS)


def score_error(row, steps):
    """E scores all post-initial checks in one batch and cross-checks selected scores."""
    if row["arm"] == "D":
        require(all("batched_nll" not in check for check in row["checks"]), "D scorer")
        return 0.0
    checks = row["checks"]
    require(checks[0]["batched_nll"] is None and checks[0]["explicit"] is True, "initial scorer")
    errors = []
    for c in checks[1:]:
        batched = c["batched_nll"]
        require(positive(batched), "invalid batched score")
        explicit = c["step"] == steps or near_target(batched)
        require(c["explicit"] is explicit, "scorer selection")
        delta = abs(batched - c["nll"])
        if explicit:
            require(delta <= TOLERANCE, "FP32 scorer difference exceeds tolerance")
            errors.append(delta)
        else:
            require(delta == 0, "batched score must be used")
    return max(errors)


def audit_run(r, steps, expected, last):
    require(r["arm"] in ("D", "E"), "unknown training path")
    # Both use the historical five-update graph and all v2.4 evidence requirements.
    prev.audit_run(r, steps, expected, last)
    return score_error(r, steps)


def details(seed, order, d, e, error):
    dj, ej = [(r["end_mj"] - r["start_mj"]) / 1000 for r in (d, e)]
    return dict(
        seed=seed,
        order=order,
        baseline_seconds=d["complete_seconds"],
        optimized_seconds=e["complete_seconds"],
        speedup=d["complete_seconds"] / e["complete_seconds"],
        baseline_j=dj,
        optimized_j=ej,
        energy_saving_pct=100 * (1 - ej / dj),
        baseline_nll=d["val_nll"],
        optimized_nll=e["val_nll"],
        delta_nll=e["val_nll"] - d["val_nll"],
        scorer_error=error,
        targets={
            k: dict(baseline=d["targets"][k], optimized=e["targets"][k]) for k in prev.THRESHOLDS
        },
    )


def verify(report):
    steps = report["config"]["steps"]
    require(report["schema"] == SCHEMA and report["config"] == configuration(steps), "protocol")
    require(
        type(report["game_monitor"]) is bool
        and type(report["boundary_hook"]) is bool
        and all(
            isinstance(report[k], str) and report[k].strip()
            for k in ("torch", "cuda", "gpu", "driver", "python")
        ),
        "environment",
    )
    require(positive(report["setup_seconds"]) and positive(report["campaign_seconds"]), "duration")
    train, val, manifest = prev.base.corpus()
    require(digest(json.dumps(manifest, sort_keys=True).encode()) == prev.SOURCE, "source revision")
    require(
        report["corpus"] == manifest
        and report["validation_sha256"] == digest(val)
        and report["val_tokens"] == len(val) // (prev.base.CONTEXT + 1) * prev.base.CONTEXT,
        "corpus",
    )
    require(len(report["pairs"]) == len(ORDERS), "pair count")
    pairs, starts, rows = [], set(), []
    elapsed, last = report["setup_seconds"], 0
    for pair, seed, order in zip(report["pairs"], prev.base.SEEDS, ORDERS):
        require(
            pair["seed"] == seed and [r["arm"] for r in pair["runs"]] == list(order), "pair order"
        )
        expected = digest(prev.schedule(train, seed, steps))
        error = 0.0
        for r in pair["runs"]:
            error = max(error, audit_run(r, steps, expected, last))
            require(
                report["game_monitor"] or not (r["game_start"] or r["game_end"]), "monitor disabled"
            )
            elapsed += r["complete_seconds"]
            last = r["end_mj"]
        d, e = sorted(pair["runs"], key=lambda r: r["arm"])
        require(
            d["initial_sha256"] == e["initial_sha256"] and d["initial_nll"] == e["initial_nll"],
            "paired initialization",
        )
        starts.add(d["initial_sha256"])
        pairs.append((d, e))
        rows.append(details(seed, order, d, e, error))
    require(
        len(starts) == len(pairs) and elapsed <= report["campaign_seconds"], "campaign consistency"
    )
    summary = prev.summarize(pairs, steps, sum(map(len, train)), report["val_tokens"])
    summary.update(
        pair_details=rows,
        max_scorer_error=max(r["scorer_error"] for r in rows),
        baseline_checkpoint_seconds=median(d["checkpoint_seconds"] for d, e in pairs),
        optimized_checkpoint_seconds=median(e["checkpoint_seconds"] for d, e in pairs),
    )
    return summary


if __name__ == "__main__":
    print(json.dumps(verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2))
