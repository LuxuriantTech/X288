"""Standard-library audit for the release's paired full-training runs."""

import json
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studies.context24 import graph_audit as original
from studies.context24 import train_audit as base

require, positive, digest = base.require, base.positive, base.digest
ORDERS = ("CD", "DC", "DC", "CD")
WARM, GROUP, INTERVAL = 5, 5, 80
BUDGETS = (640, 1280)
THRESHOLDS = ("2.0", "2.5")
SCHEMA = "x288-2.4.0-training"
SOURCE = "af699ecf21f5ad087958b75890383df5d980670f6767845c4c0d722abf83260c"


def configuration(steps):
    require(type(steps) is int and steps in BUDGETS, "unsupported update budget")
    config = {k: v for k, v in original.CONFIG.items() if k not in ("B", "target_nll")}
    return dict(
        config,
        steps=steps,
        D="grouped-graph+bf16-residual-and-norm-views",
        graph_width={"C": 1, "D": GROUP},
        thresholds=list(THRESHOLDS),
        second_seed_offset=10000 if steps > 640 else None,
    )


def schedule(train, seed, steps):
    """Use exactly the historical input sequence, then a fresh deterministic extension."""
    require(steps in BUDGETS, "unsupported schedule")
    prefix = base.sample(train, seed)
    return prefix if steps == 640 else prefix + base.sample(train, seed + 10000)


def targets(checks):
    return {
        key: next(
            (dict(step=r["step"], seconds=r["seconds"]) for r in checks if r["nll"] <= float(key)),
            None,
        )
        for key in THRESHOLDS
    }


def audit_run(r, steps, expected, last):
    width = 1 if r["arm"] == "C" else GROUP
    require(r["batches_sha256"] == r["consumed_sha256"] == expected, "batch provenance")
    require(
        r["changed"] == r["trainable"] == r["gradients"] == r["moment_pairs"] == base.TENSORS
        and r["parameters"] == base.PARAMS,
        "parameter coverage",
    )
    require(r["steps_min"] == r["steps_max"] == steps, "optimizer budget")
    require(
        r["pre_capture_steps"] == r["post_capture_steps"] == [WARM, WARM],
        "capture cannot change optimizer counters",
    )
    require(
        r["eager_updates"] == WARM
        and r["updates_per_replay"] == width
        and r["replays"] == (steps - WARM) // width,
        "replay budget",
    )
    for key in ("initial_sha256", "final_sha256", "checkpoint_sha256", "moments_sha256"):
        require(original.valid_hash(r[key]), key)
    require(r["initial_sha256"] != r["final_sha256"] == r["reload_sha256"], "weight reload")
    losses = r["losses"]
    require(len(losses) == steps and all(map(positive, losses)), "training loss")
    for i in range(width):
        require(len(set(losses[WARM + i :: width])) > 1, "constant replay slot")
    require(type(r["game_start"]) is type(r["game_end"]) is bool, "monitor")
    require(
        type(r["start_mj"]) is type(r["end_mj"]) is int
        and 0 < r["start_mj"] < r["end_mj"]
        and last <= r["start_mj"],
        "cumulative meter",
    )
    for key in ("complete_seconds", "checkpoint_seconds", "peak_bytes", "capture_seconds"):
        require(positive(r[key]), key)
    checks = r["checks"]
    require(
        [c["step"] for c in checks] == list(range(0, steps + 1, INTERVAL)), "validation schedule"
    )
    elapsed = 0
    for row in checks:
        require(row["steps_min"] == row["steps_max"] == row["step"], "counter trace")
        require(
            positive(row["nll"]) and positive(row["seconds"]) and elapsed < row["seconds"],
            "validation trace",
        )
        elapsed = row["seconds"]
    require(
        r["capture_seconds"] < checks[1]["seconds"] - checks[0]["seconds"]
        and elapsed + r["checkpoint_seconds"] <= r["complete_seconds"],
        "elapsed",
    )
    require(r["targets"] == targets(checks) and r["target"] == r["targets"]["2.0"], "first hits")
    require(
        r["val_nll"] == checks[-1]["nll"] == r["reload_nll"] < r["initial_nll"] == checks[0]["nll"],
        "quality and reload",
    )


def compare_hits(pairs, key):
    hits = [(c["targets"][key], d["targets"][key]) for c, d in pairs]
    times = [[h["seconds"] for h in arm if h is not None] for arm in zip(*hits)]
    matched = [x["seconds"] / y["seconds"] for x, y in hits if x and y]
    n = len(pairs)
    return dict(
        baseline_hits=len(times[0]),
        optimized_hits=len(times[1]),
        matched_hits=len(matched),
        baseline_seconds=median(times[0]) if len(times[0]) == n else None,
        optimized_seconds=median(times[1]) if len(times[1]) == n else None,
        speedup=median(matched) if len(matched) == n else None,
        wins=sum(x > 1 for x in matched),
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
    train, val, manifest = base.corpus()
    require(digest(json.dumps(manifest, sort_keys=True).encode()) == SOURCE, "frozen source files")
    require(
        report["corpus"] == manifest
        and report["validation_sha256"] == digest(val)
        and report["val_tokens"] == len(val) // (base.CONTEXT + 1) * base.CONTEXT,
        "corpus",
    )
    require(len(report["pairs"]) == len(ORDERS), "pair count")
    pairs, starts = [], set()
    elapsed, last = report["setup_seconds"], 0
    for pair, seed, order in zip(report["pairs"], base.SEEDS, ORDERS):
        require(
            pair["seed"] == seed and [r["arm"] for r in pair["runs"]] == list(order), "pair order"
        )
        expected = digest(schedule(train, seed, steps))
        for r in pair["runs"]:
            audit_run(r, steps, expected, last)
            require(
                report["game_monitor"] or not (r["game_start"] or r["game_end"]), "monitor disabled"
            )
            elapsed += r["complete_seconds"]
            last = r["end_mj"]
        c, d = sorted(pair["runs"], key=lambda r: r["arm"])
        require(
            c["initial_sha256"] == d["initial_sha256"] and c["initial_nll"] == d["initial_nll"],
            "paired initialization",
        )
        starts.add(c["initial_sha256"])
        pairs.append((c, d))
    require(
        len(starts) == len(pairs) and elapsed <= report["campaign_seconds"], "campaign consistency"
    )
    return summarize(pairs, steps, sum(map(len, train)), report["val_tokens"])


def summarize(pairs, steps, train_bytes, val_tokens):
    def joules(r):
        return (r["end_mj"] - r["start_mj"]) / 1000

    ratios = [c["complete_seconds"] / d["complete_seconds"] for c, d in pairs]
    savings = [100 * (1 - joules(d) / joules(c)) for c, d in pairs]
    deltas = [d["val_nll"] - c["val_nll"] for c, d in pairs]
    result = dict(
        parameters=base.PARAMS,
        tensors=base.TENSORS,
        steps=steps,
        batch=base.BATCH,
        context=base.CONTEXT,
        tokens=steps * base.BATCH * base.CONTEXT,
        train_bytes=train_bytes,
        val_tokens=val_tokens,
        pairs=len(pairs),
        interval=INTERVAL,
        speedup=median(ratios),
        speedup_min=min(ratios),
        speedup_max=max(ratios),
        speed_wins=sum(x > 1 for x in ratios),
        energy_saving_pct=median(savings),
        energy_saving_min_pct=min(savings),
        energy_saving_max_pct=max(savings),
        energy_wins=sum(x > 0 for x in savings),
        delta_nll=median(deltas),
        max_delta_nll=max(deltas),
        quality_pass=max(deltas) <= base.CONFIG["tolerance_nats"],
        identical_finals=sum(c["final_sha256"] == d["final_sha256"] for c, d in pairs),
        identical_moments=sum(c["moments_sha256"] == d["moments_sha256"] for c, d in pairs),
        identical_loss_traces=sum(c["losses"] == d["losses"] for c, d in pairs),
        targets={key: compare_hits(pairs, key) for key in THRESHOLDS},
    )
    for name, arm in zip(("baseline", "optimized"), zip(*pairs)):
        result[name + "_seconds"] = median(r["complete_seconds"] for r in arm)
        result[name + "_capture_seconds"] = median(r["capture_seconds"] for r in arm)
        result[name + "_nll"] = median(r["val_nll"] for r in arm)
        result[name + "_j"] = median(joules(r) for r in arm)
        result[name + "_peak_mib"] = max(r["peak_bytes"] for r in arm) / 2**20
        if steps > 640:
            result[name + "_at_640_nll"] = median(r["checks"][640 // INTERVAL]["nll"] for r in arm)
            result[name + "_improvement_after_640"] = median(
                r["checks"][640 // INTERVAL]["nll"] - r["val_nll"] for r in arm
            )
    return result


if __name__ == "__main__":
    print(json.dumps(verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2))
