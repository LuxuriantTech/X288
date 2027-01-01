"""Verify the independent v2.4 / v2.5 inference comparison offline."""

import argparse
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "release24"
sys.path[:0] = [str(HERE), str(OLD), str(HERE.parent)]

import replay24 as prior
import long24
import protocol25 as spec
import prefill25
import decode25
from replay24 import a, read, require

HISTORY = {
    "structured": ("inference", "5d1919a7086e6f6658d74249c6b90929766ba3692a635bf6a370c6d7fc495538"),
    "source": ("source", "847275cb9fd789b56ea8b0d90b48cbb265b4a512eee93786f6be24b508ca9eb7"),
    "long": ("long", "7773ec4c8ae0979f9cfc36362d26f2e83083406c5b4dfa278bdc0b22a5feb841"),
}
ARMS = ("v24", "v25")
# These labels are internal positions in the previous statistics routines.
# The trace verifier sees the actual nova policy for both measurements.
SLOTS = dict(zip(ARMS, prior.ARMS, strict=True))
RESAMPLES = 10_000


def historical(group):
    name, digest = HISTORY[group]
    return read(OLD / "results" / (name + ".json"), digest)


def check_fields(record, expected, label):
    for k, v in expected.items():
        require(k in record and type(record[k]) is type(v) and record[k] == v, f"{label}: {k}")


def matrix_plan(budget, excluded=()):
    # FP16 QKV, attention output, paired gate/up, down projection in each
    # of 36 layers. Recompute sizes independently of the GPU allocator.
    sizes = [2 * 4096 * cols for cols in (6144, 4096, 24576, 12288)] * 36
    selected = {}
    for i, size in enumerate(sizes):
        if i not in excluded and size <= budget:
            selected[i] = size
            budget -= size
    return selected


def optimizer(raw):
    require(set(raw["optimizer"]) == set(ARMS), "Optimizer arms")
    base = matrix_plan(raw["cache_bytes"])
    require(
        len(base) == raw["cache_matrices"] and sum(base.values()) == raw["cache_bytes"],
        "Baseline matrix plan",
    )
    candidate = raw["optimizer"]["v25"]
    free, budget, fast = (candidate[k] for k in ("free_before_bytes", "budget_bytes", "fast"))
    require(
        type(free) is int
        and 0 <= free < 2**64
        and type(fast) is bool
        and type(budget) is int
        and 0 <= budget <= prefill25.BUDGET,
        "Cache options",
    )
    extra = matrix_plan(min(budget, max(0, free - prefill25.RESERVE)), base)
    shapes = len({n for lengths in spec.LENGTHS.values() for n in lengths})
    for arm in ARMS:
        added = extra if arm == "v25" else {}
        check_fields(
            raw["optimizer"][arm],
            dict(
                source_sha256=sha256(prior.prefill24.source()).hexdigest(),
                tail_enabled=True,
                tail_plans=shapes,
                tail_rows=128,
                fused_stores=36 * shapes,
                restore_calls=(144 - len(base) - len(added)) * shapes,
                extra_weight_bytes=sum(added.values()),
            ),
            arm + " prefill",
        )
    check_fields(
        candidate,
        dict(
            fast_source_sha256=sha256(prefill25.source()).hexdigest() if fast else None,
            reserve_bytes=prefill25.RESERVE,
            base_matrices=len(base),
            extra_matrices=len(extra),
            head_calls=36 * shapes if fast else 0,
            activation_calls=36 * shapes if fast else 0,
        ),
        "Candidate kernels",
    )


def runtime(raw):
    check_fields(
        raw,
        dict(
            a.IDENTITY, seed=spec.SEED, capacity=spec.CAPACITY, limit=spec.LIMIT, game_monitor=True
        ),
        "Runtime",
    )
    require(spec.CAPACITY == 8464 and spec.LIMIT == 48, "Unexpected context geometry")
    require(a.prior_digest() == raw["prior_sha256"], "Legacy proposal hash")
    require(
        sha256(prior.draft23.gpu_table()).hexdigest() == raw["table_sha256"], "Nova proposal hash"
    )
    for k in ("device", "driver"):
        require(isinstance(raw[k], str) and raw[k].strip(), "Missing " + k)
    setup = raw["setup_seconds"]
    require(
        set(setup) == set(ARMS)
        and all(type(v) in (float, int) and isfinite(v) and v > 0 for v in setup.values()),
        "Graph construction time",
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
    optimizer(raw)
    calibration = raw["decode"]
    check_fields(
        calibration,
        dict(device=raw["device"], capacity=raw["capacity"], repeats=decode25.REPEATS),
        "Decode calibration",
    )
    require(
        all(
            type(case[k]) is int for case in calibration["cases"] for k in ("n", "splits", "width")
        ),
        "Calibration geometry",
    )
    result = {k: v for k, v in raw.items() if k not in ("windows", "scalar")}
    result["decode"] = decode25.verify(calibration)
    json.dumps(result, allow_nan=False)
    return result


def controls(raw):
    inputs = spec.inputs()
    require(set(inputs) == set(spec.LENGTHS) == set(spec.ROUNDS) == set(HISTORY), "Cohorts")
    all_keys = [k for group in inputs.values() for k in group]
    require(
        len(all_keys) == len(set(all_keys)) and set(all_keys) == set(raw["scalar"]), "Scalar IDs"
    )
    cohorts = {}
    for group, records in inputs.items():
        archive = historical(group)
        prefixes = (
            {k: q["ids"] for k, q in long24.frozen().items()}
            if group == "long"
            else archive["prefixes"]
        )
        lengths = spec.LENGTHS[group]
        families = sorted({key.rsplit("-", 1)[0] for key in prefixes})
        keys = {f"{family}-{n}" for family in families for n in lengths}
        require(set(records) == keys, "Changed cohort: " + group)
        for key in sorted(keys):
            prefix, scalar = records[key], raw["scalar"][key]
            require(
                prefix == prefixes[key] and len(prefix) == int(key.rsplit("-", 1)[1]),
                "Changed prompt: " + key,
            )
            require(scalar["ids"] == archive["scalar"][key]["ids"], "Historical drift: " + key)
            a.replay(prefix, scalar, "scalar")
        categories = {q["family"]: q.get("category", "code") for q in archive.get("cases", [])}
        cohorts[group] = families, records, categories
    return cohorts


def validate_windows(raw, cohorts):
    plan = list(spec.schedule())
    require(len(plan) == len(raw["windows"]), "Window count")
    expected = {
        (g, n, r, arm)
        for g in cohorts
        for n in spec.LENGTHS[g]
        for r in range(spec.ROUNDS[g])
        for arm in ARMS
    }
    require(
        len(plan) == len(expected) and {tuple(p[:4]) for p in plan} == expected,
        "Incomplete comparison plan",
    )
    previous = 0
    plans = {g: [] for g in cohorts}
    windows = {g: [] for g in cohorts}
    for w, (g, n, r, arm, order) in zip(raw["windows"], plan, strict=True):
        check_fields(
            w,
            dict(group=g, target=n, round=r, method=arm, game_running=False, order=order),
            "Window schedule",
        )
        require(
            type(w["start_mj"]) is int
            and type(w["end_mj"]) is int
            and previous <= w["start_mj"] < w["end_mj"],
            "Counter overlap",
        )
        previous = w["end_mj"]
        plans[g].append((n, r, "nova", order))
        windows[g].append(dict(w, method="nova"))
    counters = {}
    for g, (families, prefixes, _) in cohorts.items():
        replay = dict(raw, prefixes=prefixes, windows=windows[g])
        verified = a.validate_windows(replay, families, plans[g])
        for k in prefixes:
            for slot in prior.ARMS:
                counters[slot, k] = verified["nova", k]
    return counters


def compare(windows, counters):
    methods, delta = prior.compare(windows, counters)
    return {arm: methods[slot] for arm, slot in SLOTS.items()}, delta


def summary(raw, group, cohort, lengths, counters, draws):
    families, prefixes, categories = cohort
    windows = [
        dict(w, method=SLOTS[w["method"]])
        for w in raw["windows"]
        if w["group"] == group and w["target"] in lengths
    ]
    rounds = []
    for i in range(spec.ROUNDS[group]):
        arms, delta = compare([w for w in windows if w["round"] == i], counters)
        rounds.append(dict(round=i, **arms, delta=delta))
    tasks = []
    base_n = min(spec.LENGTHS[group])
    for f in families:
        ids = [raw["scalar"][f"{f}-{n}"]["ids"] for n in lengths]
        base = raw["scalar"][f"{f}-{base_n}"]["ids"]
        task = dict(
            family=f,
            category=categories.get(f, "code"),
            tokens=sum(map(len, ids)),
            eos=sum(seq[-1] in prior.trace23.EOS for seq in ids),
            changed_length=sum(len(seq) != len(base) for seq in ids),
            changed_output=sum(seq != base for seq in ids),
        )
        if len(lengths) == 1:
            for field in ("eos", "changed_length", "changed_output"):
                task[field] = bool(task[field])
        tasks.append(task)
    methods, delta = compare(windows, counters)
    paired, samples = prior.paired(
        windows, tasks, {k: k.rsplit("-", 1)[0] for k in prefixes}, draws
    )
    delta.update(paired)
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


def aggregate(raw, group, cohort, counters, seed):
    families, prefixes, _ = cohort
    rng = random.Random(seed)
    draws = [[rng.randrange(len(families)) for _ in families] for _ in range(RESAMPLES)]
    by_length = {}
    lengths = sorted(spec.LENGTHS[group])
    for n in lengths:
        entry, estimates = summary(raw, group, cohort, [n], counters, draws)
        by_length[str(n)] = entry
        if n == lengths[0]:
            base, reference = entry["delta"], estimates
        else:
            delta = entry["delta"]
            for stage in prior.STAGES:
                label = ("" if stage == "decode" else stage + "_") + f"vs{lengths[0]}"
                key = stage + "_pct"
                delta[label + "_pp"] = delta[key] - base[key]
                delta[label + "_ci95_pp"] = a.interval(
                    [x - y for x, y in zip(estimates[stage], reference[stage], strict=True)]
                )
    if len(lengths) == 1:
        pooled = by_length[str(lengths[0])]
    else:
        pooled, _ = summary(raw, group, cohort, lengths, counters, draws)
    windows = [w for w in raw["windows"] if w["group"] == group]
    rows = [r for w in windows for r in w["responses"]]
    return dict(
        families=len(families),
        scalar_requests=len(prefixes),
        windows=len(windows),
        requests=len(rows),
        matched_ids=sum(len(r["ids"]) for r in rows),
        game_windows=sum(w["game_running"] for w in windows),
        bootstrap_seed=seed,
        resamples=RESAMPLES,
        lengths=by_length,
        pooled=pooled,
    )


def verify(raw):
    """Reject incomplete or inconsistent evidence before producing any statistics."""
    metadata = runtime(raw)
    cohorts = controls(raw)
    counters = validate_windows(raw, cohorts)
    result = {
        group: aggregate(raw, group, cohorts[group], counters, spec.SEED + i)
        for i, group in enumerate(HISTORY, 1)
    }
    fields = ("families", "scalar_requests", "requests", "matched_ids", "windows")
    groups = {name: {k: summary[k] for k in fields} for name, summary in result.items()}
    result["coverage"] = dict(
        groups=groups, **{k: sum(g[k] for g in groups.values()) for k in fields}
    )
    result["runtime"] = metadata
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=HERE / "results" / "inference.json")
    args = parser.parse_args()
    print(json.dumps(verify(read(args.input)), allow_nan=False, indent=2))
