"""Audit the standalone eager vs CUDA graph follow-up. Requires only the standard library."""

import json
from pathlib import Path
from statistics import median
import sys

if __package__:
    from . import train_audit as base
else:
    import train_audit as base

require, positive, digest = base.require, base.positive, base.digest
ORDERS = ("BC", "CB", "CB", "BC")
WARM, INTERVAL, TARGET = 5, 80, 2.0
CONFIG = {k: v for k, v in base.CONFIG.items() if k != "A"}
CONFIG.update(
    C="sdpa+fused+capturable+graph", warm_updates=WARM, check_interval=INTERVAL, target_nll=TARGET
)


def first_hit(checks):
    return next(
        (dict(step=c["step"], seconds=c["seconds"]) for c in checks if c["nll"] <= TARGET), None
    )


def valid_hash(value):
    return (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def audit_run(run, expected, last_mj):
    require(run["batches_sha256"] == run["consumed_sha256"] == expected, "input sequence")
    require(run["steps_min"] == run["steps_max"] == base.STEPS, "optimizer budget")
    require(
        run["changed"]
        == run["trainable"]
        == run["gradients"]
        == run["moment_pairs"]
        == base.TENSORS
        and run["parameters"] == base.PARAMS,
        "training coverage",
    )
    for key in ("initial_sha256", "final_sha256", "checkpoint_sha256", "moments_sha256"):
        require(valid_hash(run[key]), key)
    require(
        run["initial_sha256"] != run["final_sha256"] == run["reload_sha256"], "reloaded weights"
    )
    require(len(run["losses"]) == base.STEPS and all(map(positive, run["losses"])), "training loss")
    require(len(set(run["losses"])) > WARM + 1, "static loss buffer")
    require(type(run["game_start"]) is type(run["game_end"]) is bool, "monitor")
    require(
        type(run["start_mj"]) is type(run["end_mj"]) is int
        and 0 < run["start_mj"] < run["end_mj"]
        and last_mj <= run["start_mj"],
        "counter",
    )
    for key in ("complete_seconds", "checkpoint_seconds", "peak_bytes"):
        require(positive(run[key]), key)
    checks = run["checks"]
    require(
        [c["step"] for c in checks] == list(range(0, base.STEPS + 1, INTERVAL)),
        "validation schedule",
    )
    elapsed = 0
    for c in checks:
        require(c["steps_min"] == c["steps_max"] == c["step"], "step trace")
        require(positive(c["nll"]) and positive(c["seconds"]) and elapsed < c["seconds"], "check")
        elapsed = c["seconds"]
    require(elapsed + run["checkpoint_seconds"] <= run["complete_seconds"], "elapsed")
    require(run["target"] == first_hit(checks), "first target")
    require(
        run["val_nll"]
        == checks[-1]["nll"]
        == run["reload_nll"]
        < checks[0]["nll"]
        == run["initial_nll"],
        "quality and reload",
    )
    if run["arm"] == "C":
        require(
            run["replays"] == base.STEPS - WARM and run["eager_updates"] == WARM, "graph budget"
        )
        require(
            positive(run["capture_seconds"])
            and run["capture_seconds"] < checks[1]["seconds"] - checks[0]["seconds"],
            "capture duration",
        )
        require(
            run["pre_capture_steps"] == run["post_capture_steps"] == [WARM, WARM],
            "capture altered optimizer step",
        )
    else:
        require(
            run["replays"] == run["capture_seconds"] == 0
            and run["eager_updates"] == base.STEPS
            and run["pre_capture_steps"] is run["post_capture_steps"] is None,
            "eager budget",
        )


def verify(report):
    require(report["schema"] == "x288-training-graph-24" and report["config"] == CONFIG, "protocol")
    require(
        type(report["game_monitor"]) is bool
        and all(
            isinstance(report[k], str) and report[k].strip()
            for k in ("torch", "cuda", "gpu", "driver", "python")
        ),
        "environment",
    )
    require(positive(report["setup_seconds"]) and positive(report["campaign_seconds"]), "duration")
    train, val, manifest = base.corpus()
    require(
        digest(json.dumps(manifest, sort_keys=True).encode())
        == "af699ecf21f5ad087958b75890383df5d980670f6767845c4c0d722abf83260c",
        "source revision",
    )
    require(
        report["corpus"] == manifest
        and report["validation_sha256"] == digest(val)
        and report["val_tokens"] == len(val) // (base.CONTEXT + 1) * base.CONTEXT,
        "validation corpus",
    )
    require(len(report["pairs"]) == len(ORDERS), "pair count")
    pairs, starts = [], set()
    elapsed, last_mj = report["setup_seconds"], 0
    for pair, seed, order in zip(report["pairs"], base.SEEDS, ORDERS):
        require(
            pair["seed"] == seed and [r["arm"] for r in pair["runs"]] == list(order), "pair order"
        )
        expected = digest(base.sample(train, seed))
        for run in pair["runs"]:
            audit_run(run, expected, last_mj)
            require(
                report["game_monitor"] or not (run["game_start"] or run["game_end"]),
                "monitor disabled",
            )
            elapsed += run["complete_seconds"]
            last_mj = run["end_mj"]
        b, c = sorted(pair["runs"], key=lambda r: r["arm"])
        require(
            b["initial_sha256"] == c["initial_sha256"] and b["initial_nll"] == c["initial_nll"],
            "initial state",
        )
        starts.add(b["initial_sha256"])
        pairs.append((b, c))
    n = len(pairs)
    require(len(starts) == n and elapsed <= report["campaign_seconds"], "campaign consistency")
    matched = [
        (b["target"]["seconds"], c["target"]["seconds"])
        for b, c in pairs
        if b["target"] and c["target"]
    ]
    ratios = [b["complete_seconds"] / c["complete_seconds"] for b, c in pairs]
    deltas = [c["val_nll"] - b["val_nll"] for b, c in pairs]

    def joules(r):
        return (r["end_mj"] - r["start_mj"]) / 1000

    savings = [100 * (1 - joules(c) / joules(b)) for b, c in pairs]
    summary = dict(
        pairs=n,
        target_nll=TARGET,
        interval=INTERVAL,
        matched_hits=len(matched),
        target_speedup=median(x / y for x, y in matched) if len(matched) == n else None,
        target_wins=sum(y < x for x, y in matched),
        complete_speedup=median(ratios),
        complete_speedup_min=min(ratios),
        complete_speedup_max=max(ratios),
        complete_wins=sum(x > 1 for x in ratios),
        energy_saving_pct=median(savings),
        energy_wins=sum(x > 0 for x in savings),
        delta_nll=median(deltas),
        max_delta_nll=max(deltas),
        quality_pass=max(deltas) <= CONFIG["tolerance_nats"],
        identical_finals=sum(b["final_sha256"] == c["final_sha256"] for b, c in pairs),
        identical_moments=sum(b["moments_sha256"] == c["moments_sha256"] for b, c in pairs),
        identical_loss_traces=sum(b["losses"] == c["losses"] for b, c in pairs),
        graph_capture_seconds=median(c["capture_seconds"] for b, c in pairs),
        peak_mib=max(r["peak_bytes"] for p in pairs for r in p) / 2**20,
    )
    for name, arm in zip(("eager", "graph"), zip(*pairs)):
        hits = [r["target"]["seconds"] for r in arm if r["target"]]
        summary[name + "_hits"] = len(hits)
        summary[name + "_target_seconds"] = median(hits) if len(hits) == n else None
        summary[name + "_complete_seconds"] = median(r["complete_seconds"] for r in arm)
        summary[name + "_nll"] = median(r["val_nll"] for r in arm)
        summary[name + "_j"] = median(joules(r) for r in arm)
    return summary


if __name__ == "__main__":
    print(json.dumps(verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2))
