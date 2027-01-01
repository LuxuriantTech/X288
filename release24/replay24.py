"""Offline v2.4 inference audit. Requires only Python and the frozen context study."""

import argparse
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STUDY = ROOT / "studies" / "context24"
RESULTS = HERE / "results"
sys.path[:0] = [str(STUDY), str(ROOT), str(HERE)]

import analysis24 as a
import bench24
import draft23
import prefill24
import source24
import trace23
from analysis24 import require, ns, interval, pct

ARMS = ("nova", "v24")
SLOTS = dict(zip(a.ARMS, ARMS, strict=True))
HISTORY = {
    "inference": "5d247574aa90f09e01a579c8dcbb84c59e0e2787e936792aa62fcbc42bf567c1",
    "source": "0553c811359351d320abad4835fedf13a7b2c3da4e62c58201a376c670a83dad",
}
CODE_INPUTS = "25d36c8f2cad90ff2c94f8b5876cab17fd6f35fc693a7fc4c3436fe3b915f9b6"
RUNTIME = (
    "device",
    "driver",
    "cache_bytes",
    "cache_matrices",
    "engine_bytes",
    "weight_bytes",
    "optimizer",
)
RESAMPLES = 10_000
STAGES = {"ttft": "prefill_us", "request": "wall_us", "decode": "decode_us"}


def read(path, digest=None):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON key")
        return obj

    def reject(value):
        raise ValueError(f"Nonfinite JSON value {value}")

    data = Path(path).read_bytes()
    if digest is not None:
        require(sha256(data).hexdigest() == digest, "Changed historical reference")
    return json.loads(data, object_pairs_hook=unique, parse_constant=reject)


def identity(raw, source):
    expected = dict(
        a.IDENTITY,
        seed=source24.SEED if source else bench24.SEED,
        inputs_sha256=CODE_INPUTS if source else bench24.INPUT_HASH,
        game_monitor=True,
    )
    for k, v in expected.items():
        require(type(raw[k]) is type(v) and raw[k] == v, "Unexpected " + k)
    for k in ("device", "driver"):
        require(isinstance(raw[k], str) and raw[k].strip(), "Missing " + k)
    require(type(raw["optimizer"]) is dict and raw["optimizer"], "Missing optimizer metadata")
    optimizer = raw["optimizer"]
    require(
        optimizer.get("source_sha256") == sha256(prefill24.source()).hexdigest()
        and all(
            type(optimizer.get(k)) is int and optimizer[k] > 0
            for k in ("restore_calls", "fused_stores")
        )
        and type(optimizer.get("extra_weight_bytes")) is int
        and optimizer["extra_weight_bytes"] == 0,
        "Optimizer identity or work",
    )
    if any(k in optimizer for k in ("tail_enabled", "tail_plans", "tail_rows")):
        require(
            type(optimizer.get("tail_enabled")) is bool
            and type(optimizer.get("tail_plans")) is int
            and optimizer["tail_plans"] >= 0
            and bool(optimizer["tail_plans"]) == optimizer["tail_enabled"]
            and type(optimizer.get("tail_rows")) is int
            and optimizer["tail_rows"] == prefill24._Tail.rows,
            "Final layer geometry",
        )
    require(
        all(
            type(raw[k]) is int
            for k in ("engine_bytes", "weight_bytes", "cache_bytes", "cache_matrices")
        )
        and 0 < raw["weight_bytes"] < raw["engine_bytes"]
        and 0 <= raw["cache_bytes"] <= 1 << 30
        and 0 <= raw["cache_matrices"] <= 144
        and bool(raw["cache_bytes"]) == bool(raw["cache_matrices"]),
        "Invalid memory metadata",
    )


def validate(raw, name, previous):
    """Check all arm labels first, then replay both with the same nova policy."""
    source = name == "source"
    identity(raw, source)
    frozen = source24.load_inputs() if source else bench24.load_inputs()
    history = read(STUDY / "results" / (name + ".json"), HISTORY[name])
    for key in ("cases", "prefixes"):
        require(raw[key] == frozen[key] == history[key], "Input mismatch: " + key)
    families = sorted({q["family"] for q in frozen["cases"]})
    lengths = source24.LENGTHS if source else bench24.LENGTHS
    keys = {f"{family}-{n}" for family in families for n in lengths}
    require(
        len(families) == (8 if source else 16)
        and len(keys) == len(frozen["cases"])
        and keys == set(raw["prefixes"]) == set(raw["scalar"]) == set(history["scalar"]),
        "Incomplete cohort",
    )
    for q in raw["cases"]:
        key, n = q["id"], q["target"]
        prefix, control = raw["prefixes"][key], raw["scalar"][key]
        require(type(n) is int and key == f"{q['family']}-{n}", "Case identity")
        require(len(prefix) == n and prefix[0] == 151644, "Chat input length")
        require(control["ids"] == history["scalar"][key]["ids"], "Historical scalar mismatch")
        a.replay(prefix, control, "scalar")

    plan = list(source24.schedule() if source else bench24.schedule(frozen["cases"]))
    require(len(raw["windows"]) == len(plan) == (8 if source else 32), "Window count")
    replay_plan, replay_windows = [], []
    for window, (target, index, slot, order) in zip(raw["windows"], plan, strict=True):
        require(window["method"] == SLOTS[slot], "Wrong arm or arm order")
        require(window["game_running"] is False, "Monitored process present")
        # This projection is for trace replay only. It also checks trace equality
        # across arms, since validate_windows keys its evidence by policy and case.
        replay_plan.append((target, index, "nova", order))
        replay_windows.append(dict(window, method="nova"))
    shared = a.validate_windows(dict(raw, windows=replay_windows), families, replay_plan, previous)
    counters = {(arm, key): shared["nova", key] for key in keys for arm in ARMS}
    return families, lengths, counters


def metrics(windows, counters):
    # For a cohort pool, join all same-arm windows in each round. Each pass
    # then covers all lengths exactly once. Never count the gaps between windows.
    passes = []
    for i in sorted({w["round"] for w in windows}):
        rows = [w for w in windows if w["round"] == i]
        passes.append(
            dict(
                method=rows[0]["method"],
                order=[k for w in rows for k in w["order"]],
                responses=[r for w in rows for r in w["responses"]],
                wall_ns=sum(w["wall_ns"] for w in rows),
                start_mj=0,
                end_mj=sum(w["end_mj"] - w["start_mj"] for w in rows),
            )
        )
    result = a.metrics(passes, counters)
    times = sorted(ns(r, "prefill_us") for w in windows for r in w["responses"])
    result["p95_ttft_ms"] = times[ceil(0.95 * len(times)) - 1] / 1e6
    return result


def compare(windows, counters):
    methods = {arm: metrics([w for w in windows if w["method"] == arm], counters) for arm in ARMS}
    # The archived comparison function expects the two historical slot names.
    delta = a.comparison({slot: methods[arm] for slot, arm in SLOTS.items()})
    for key in ("mean_wall", "p95_wall", "p95_ttft"):
        delta[key + "_pct"] = pct(methods["v24"][key + "_ms"], methods["nova"][key + "_ms"])
    return methods, delta


def paired(windows, tasks, family_of, draws):
    """Pool all observations of a family before drawing any bootstrap samples."""
    rows = {(arm, t["family"]): [] for arm in ARMS for t in tasks}
    for window in windows:
        for key, trial in zip(window["order"], window["responses"], strict=True):
            rows[window["method"], family_of[key]].append(trial)
    delta, samples = {}, {}
    for label, field in STAGES.items():
        old, new = (
            [sum(ns(row, field) for row in rows[arm, t["family"]]) for t in tasks] for arm in ARMS
        )
        # Output counts match per case. Speed ratios invert the time ratio.
        num, den = (new, old) if label == "ttft" else (old, new)

        def estimate(indices):
            return pct(sum(num[j] for j in indices), sum(den[j] for j in indices))

        for j, task in enumerate(tasks):
            task[label + "_pct"] = estimate([j])
        samples[label] = [estimate(indices) for indices in draws]
        delta[label + "_ci95"] = interval(samples[label])
        saved = [x - y for x, y in zip(old, new)]
        ranked = sorted(range(len(saved)), key=saved.__getitem__, reverse=True)
        top = sum(saved[j] for j in ranked[:3])
        prefix = "" if label == "decode" else label + "_"
        delta[prefix + "wins"] = sum(s > 0 for s in saved)
        delta[prefix + "saved_us"] = sum(saved) / 1000
        delta[prefix + "top3_share_pct"] = 100 * top / sum(saved) if sum(saved) > 0 else None
        delta[prefix + "dropped"] = [tasks[j]["family"] for j in ranked[:3]]
        delta[prefix + "drop3_pct"] = estimate(ranked[3:])
    return delta, samples


def summarize(raw, families, lengths, counters, draws):
    windows = [w for w in raw["windows"] if w["target"] in lengths]
    rounds = []
    for i in sorted({w["round"] for w in windows}):
        group = [w for w in windows if w["round"] == i]
        arms, delta = compare(group, counters)
        rounds.append(dict(round=i, **arms, delta=delta))
    cases = {q["id"]: q for q in raw["cases"]}
    tasks = []
    for family in families:
        keys = [f"{family}-{n}" for n in lengths]
        ids = [raw["scalar"][key]["ids"] for key in keys]
        base = raw["scalar"][family + "-128"]["ids"]
        task = dict(
            family=family,
            category=cases[keys[0]].get("category", "code"),
            tokens=sum(map(len, ids)),
            eos=sum(seq[-1] in trace23.EOS for seq in ids),
            changed_length=sum(len(seq) != len(base) for seq in ids),
            changed_output=sum(seq != base for seq in ids),
        )
        if len(lengths) == 1:
            for field in ("eos", "changed_length", "changed_output"):
                task[field] = bool(task[field])
        tasks.append(task)
    methods, delta = compare(windows, counters)
    paired_delta, samples = paired(
        windows, tasks, {k: v["family"] for k, v in cases.items()}, draws
    )
    delta.update(paired_delta)
    tokens = sum(t["tokens"] for t in tasks)
    count = len(families) * len(lengths)
    return dict(
        cases=count,
        tokens=tokens,
        decode_ids=tokens - count,
        eos=sum(t["eos"] for t in tasks),
        changed_lengths=sum(t["changed_length"] for t in tasks),
        changed_outputs=sum(t["changed_output"] for t in tasks),
        game_windows=sum(w["game_running"] for w in windows),
        methods=methods,
        delta=delta,
        rounds=rounds,
        tasks=tasks,
    ), samples


def cohort(raw, families, lengths, counters, seed):
    rng = random.Random(seed)
    draws = [[rng.randrange(len(families)) for _ in families] for _ in range(RESAMPLES)]
    by_length = {}
    for n in lengths:
        entry, estimates = summarize(raw, families, (n,), counters, draws)
        by_length[str(n)] = entry
        if n == 128:
            base, reference = entry["delta"], estimates
        else:
            delta = entry["delta"]
            for stage in STAGES:
                prefix = "" if stage == "decode" else stage + "_"
                key = stage + "_pct"
                delta[prefix + "vs128_pp"] = delta[key] - base[key]
                delta[prefix + "vs128_ci95_pp"] = interval(
                    [x - y for x, y in zip(estimates[stage], reference[stage], strict=True)]
                )
    pooled, _ = summarize(raw, families, lengths, counters, draws)
    rows = [r for w in raw["windows"] for r in w["responses"]]
    return dict(
        **{k: raw[k] for k in (*a.IDENTITY, *RUNTIME, "inputs_sha256", "game_monitor")},
        families=len(families),
        scalar_requests=len(raw["scalar"]),
        windows=len(raw["windows"]),
        requests=len(rows),
        matched_ids=sum(len(r["ids"]) for r in rows),
        game_windows=sum(w["game_running"] for w in raw["windows"]),
        bootstrap_seed=seed,
        resamples=RESAMPLES,
        lengths=by_length,
        pooled=pooled,
    )


def verify(primary_raw, source_raw):
    """Validate both complete cohorts before reporting any timing or energy result."""
    require(a.prior_digest() == a.IDENTITY["prior_sha256"], "Historical prior")
    require(sha256(draft23.gpu_table()).hexdigest() == a.IDENTITY["table_sha256"], "Nova prior")
    primary = validate(primary_raw, "inference", 0)
    source = validate(source_raw, "source", primary_raw["windows"][-1]["end_mj"])
    for key in RUNTIME:
        require(
            json.dumps(primary_raw[key], sort_keys=True, allow_nan=False)
            == json.dumps(source_raw[key], sort_keys=True, allow_nan=False),
            "Runtime mismatch: " + key,
        )
    result = dict(
        inference=cohort(primary_raw, *primary, a.BOOT_SEED),
        source=cohort(source_raw, *source, source24.SEED),
    )
    fields = ("families", "scalar_requests", "requests", "matched_ids", "windows")
    groups = {name: {k: data[k] for k in fields} for name, data in result.items()}
    result["coverage"] = dict(
        groups=groups, **{k: sum(g[k] for g in groups.values()) for k in fields}
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", type=Path, default=RESULTS / "inference.json")
    parser.add_argument("--source", type=Path, default=RESULTS / "source.json")
    args = parser.parse_args()
    print(json.dumps(verify(read(args.primary), read(args.source)), indent=2, allow_nan=False))
