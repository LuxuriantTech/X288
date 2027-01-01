"""Replay the Qwen3-8B context sweep offline and recompute paired estimates."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import ceil, isfinite
from pathlib import Path
import random
from struct import Struct
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import draft23
import trace23
import width22

TARGETS = (128, 512, 1024, 2048)
ARMS = ("vector", "nova")
RESAMPLES = 10_000
BOOT_SEED = 240132
IDENTITY = dict(
    model="8B",
    revision="b968826d9c46dd6066d109eabc6255188de91218",
    bits=4,
    capacity=2320,
    limit=48,
    seed=240131,
    table_sha256="468eda09027950332469a3fbdb1152d801df878470dfb129c68434091f27210c",
    prior_sha256="cdd43b4de16a67a63f12159f81585ac085dc089843399212c39ca281c739b884",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ns(row, field):
    """live.complete records integer nanoseconds divided by 1000."""
    us = row[field]
    require(type(us) in (float, int) and 0 <= us < 2**53 and isfinite(us), "Invalid " + field)
    value = round(us * 1000)
    require(value / 1000 == us, "Sub-nanosecond precision")
    return value


def replay(prefix, row, method):
    prefill, decode, wall = (ns(row, key) for key in ("prefill_us", "decode_us", "wall_us"))
    require(prefill > 0 and prefill + decode <= wall, "Request timing")
    require(decode > 0 or len(row["ids"]) == 1, "Missing decode time")
    return trace23.verify(prefix, row["ids"], row["trace"], method, IDENTITY["limit"])


def prior_digest():
    """Recreate wide.draft_table as little-endian int32 without NumPy."""
    pack = Struct("<7i").pack
    default = pack(*width22.propose(-1))
    rows = {k: pack(*width22.propose(k)) for k in width22.PRIOR}
    digest = sha256()
    for k in range(151936):
        digest.update(rows.get(k, default))
    return digest.hexdigest()


def validate(raw):
    # The runner has no GPU imports at module scope. Its frozen manifest binds
    # each input token sequence to the human-readable workload and family.
    if __package__:
        from . import bench24
    else:
        import bench24

    for key, expected in IDENTITY.items():
        require(type(raw[key]) is type(expected) and raw[key] == expected, "Identity: " + key)
    require(sha256(draft23.gpu_table()).hexdigest() == raw["table_sha256"], "Draft table")
    require(prior_digest() == raw["prior_sha256"], "Legacy prior")
    require(raw["inputs_sha256"] == bench24.INPUT_HASH, "Workload digest")
    require(type(raw["game_monitor"]) is bool, "Game monitor")
    for key in ("device", "driver"):
        require(isinstance(raw[key], str) and raw[key].strip(), "Missing " + key)
    require(type(raw["cache_bytes"]) is int and 0 <= raw["cache_bytes"] <= 1 << 30, "Cache")
    require(
        all(type(raw[k]) is int for k in ("engine_bytes", "weight_bytes", "cache_matrices"))
        and 0 < raw["weight_bytes"] < raw["engine_bytes"]
        and 0 <= raw["cache_matrices"] <= 144
        and bool(raw["cache_matrices"]) == bool(raw["cache_bytes"]),
        "Memory metadata",
    )
    cases, prefixes, scalar = raw["cases"], raw["prefixes"], raw["scalar"]
    frozen = bench24.load_inputs()
    require(cases == frozen["cases"] and prefixes == frozen["prefixes"], "Changed workload")
    families = sorted({q["family"] for q in cases})
    keys = {f"{family}-{n}" for family in families for n in TARGETS}
    require(len(families) == 16 and len(cases) == len(keys), "Incomplete cohort")
    require(keys == set(prefixes) == set(scalar) == {q["id"] for q in cases}, "Case IDs")
    for q in cases:
        key, n = q["id"], q["target"]
        require(type(n) is int and key == f"{q['family']}-{n}", "Family mapping")
        require(len(prefixes[key]) == n and prefixes[key][0] == 151644, "Chat length")
        replay(prefixes[key], scalar[key], "scalar")

    plan = list(bench24.schedule(cases))
    require(len(raw["windows"]) == len(plan) == 32, "Window count")
    return families, validate_windows(raw, families, plan)


def validate_windows(raw, families, plan, previous=0):
    """Check all paired measurements against the frozen plan and scalar outputs."""
    require(len(raw["windows"]) == len(plan), "Incomplete schedule")
    scalar, prefixes = raw["scalar"], raw["prefixes"]
    paired, counters, traces = {}, {}, {}
    for w, (target, index, arm, order) in zip(raw["windows"], plan):
        require(
            type(w["target"]) is int
            and type(w["round"]) is int
            and (w["target"], w["round"], w["method"], w["order"]) == (target, index, arm, order),
            "Window schedule",
        )
        require(
            all(type(w[k]) is bool for k in ("game_running", "game_start", "game_end"))
            and w["game_running"] == (w["game_start"] or w["game_end"])
            and (raw["game_monitor"] or not w["game_running"]),
            "Game annotation",
        )
        require(len(order) == len(w["responses"]) == len(families), "Request count")
        require(set(order) == {f"{f}-{target}" for f in families}, "Window cohort")
        require(paired.setdefault((target, index), order) == order, "Unpaired request order")
        start, end, wall = (w[k] for k in ("start_mj", "end_mj", "wall_ns"))
        require(
            all(type(v) is int and 0 < v < 2**64 for v in (start, end, wall))
            and previous <= start < end,
            "Energy or clock interval",
        )
        previous = end
        temps = w["temperatures_c"]
        require(
            len(temps) == 2 and all(type(t) is int and 0 < t < 130 for t in temps), "Temperature"
        )
        elapsed = 0
        for key, row in zip(order, w["responses"]):
            require(row["ids"] == scalar[key]["ids"], "Scalar mismatch: " + key)
            info = replay(prefixes[key], row, arm)
            require(counters.setdefault((arm, key), info) == info, "Dispatch drift")
            require(traces.setdefault((arm, key), row["trace"]) == row["trace"], "Trace drift")
            elapsed += ns(row, "wall_us")
        require(elapsed <= wall, "Window shorter than requests")
    return counters


def metrics(windows, counters):
    rows = [r for w in windows for r in w["responses"]]
    total = sum(len(r["ids"]) for r in rows)
    decoded = total - len(rows)
    require(decoded > 0, "No post-prefill IDs")
    times = sorted(ns(r, "wall_us") for r in rows)
    decode_ns = sum(ns(r, "decode_us") for r in rows)
    wall = sum(w["wall_ns"] for w in windows)
    energy = sum(w["end_mj"] - w["start_mj"] for w in windows)
    # Dispatch work is deterministic. Report it once per pass.
    first = windows[0]
    widths = Counter(s[0] for r in first["responses"] for s in r["trace"])
    info = Counter()
    for key in first["order"]:
        info.update(counters[first["method"], key])
    return dict(
        requests=len(rows),
        tokens=total,
        decode_ids=decoded,
        wall_ns=wall,
        energy_mj=energy,
        decode_tps=decoded * 1e9 / decode_ns,
        ms_per_dispatch=decode_ns / (1e6 * info["calls"] * len(windows)),
        request_tps=total * 1e9 / sum(times),
        e2e_tps=total * 1e9 / wall,
        ttft_ms=sum(ns(r, "prefill_us") for r in rows) / len(rows) / 1e6,
        j_per_id=energy / 1000 / total,
        mean_wall_ms=sum(times) / len(rows) / 1e6,
        p95_wall_ms=times[ceil(0.95 * len(times)) - 1] / 1e6,
        widths=[widths[i] for i in (1, 2, 4, 8)],
        dispatches=info.pop("calls"),
        **info,
    )


def pct(new, old):
    return 100 * (new / old - 1) if old else None


def comparison(methods):
    old, new = (methods[a] for a in ARMS)
    return {
        label + "_pct": pct(new[k], old[k])
        for label, k in (
            ("decode", "decode_tps"),
            ("e2e", "e2e_tps"),
            ("calls", "dispatches"),
            ("cost_per_call", "ms_per_dispatch"),
            ("request", "request_tps"),
            ("ttft", "ttft_ms"),
            ("energy", "j_per_id"),
        )
    }


def interval(values):
    if None in values:
        return None
    data = sorted(values)

    def quantile(p):
        x = p * (len(data) - 1)
        lo = int(x)
        return data[lo] + (x - lo) * (data[ceil(x)] - data[lo])

    return [quantile(0.025), quantile(0.975)]


def paired_stats(keys, windows, tasks, draws):
    # Sum all paired observations before resampling. With equal output counts
    # in both arms the throughput ratio equals the inverse time ratio.
    rows = {
        (w["method"], w["round"], k): r for w in windows for k, r in zip(w["order"], w["responses"])
    }
    rounds = sorted({w["round"] for w in windows})
    delta = {}
    for label, field in (("decode", "decode_us"), ("request", "wall_us"), ("ttft", "prefill_us")):
        old, new = ([sum(ns(rows[arm, i, k], field) for i in rounds) for k in keys] for arm in ARMS)
        numerator, denominator = (new, old) if label == "ttft" else (old, new)

        def estimate(indices):
            if label == "decode" and not any(tasks[j]["tokens"] > 1 for j in indices):
                return None
            return pct(sum(numerator[j] for j in indices), sum(denominator[j] for j in indices))

        for j, task in enumerate(tasks):
            task[label + "_pct"] = estimate([j])
        samples = [estimate(indices) for indices in draws]
        delta[label + "_ci95"] = interval(samples)
        if label == "decode":
            decode_draws = samples
            saved = [a - b for a, b in zip(old, new)]
            ranked = sorted(range(len(saved)), key=saved.__getitem__, reverse=True)
            top = sum(saved[j] for j in ranked[:3])
            delta.update(
                wins=sum(s > 0 and t["tokens"] > 1 for s, t in zip(saved, tasks)),
                saved_us=sum(saved) / 1000,
                top3_share_pct=100 * top / sum(saved) if sum(saved) > 0 else None,
                dropped=[tasks[j]["family"] for j in ranked[:3]],
                drop3_pct=estimate(ranked[3:]),
            )
    return delta, decode_draws


def summarize(raw, families, counters, target, draws, expected_rounds=4):
    windows = [w for w in raw["windows"] if w["target"] == target]
    rounds = []
    for i in sorted({w["round"] for w in windows}):
        pair = [w for w in windows if w["round"] == i]
        require(len(pair) == 2 and {w["method"] for w in pair} == set(ARMS), "Incomplete pair")
        arms = {w["method"]: metrics([w], counters) for w in pair}
        rounds.append(dict(round=i, **arms, delta=comparison(arms)))
    require(len(rounds) == expected_rounds, "Rotation count")
    methods = {a: metrics([w for w in windows if w["method"] == a], counters) for a in ARMS}
    keys = [f"{family}-{target}" for family in families]
    cases = {q["id"]: q for q in raw["cases"]}
    tasks = []
    for family, key in zip(families, keys):
        ids = raw["scalar"][key]["ids"]
        base = raw["scalar"][f"{family}-{TARGETS[0]}"]["ids"]
        tasks.append(
            dict(
                family=family,
                category=cases[key].get("category", "code"),
                tokens=len(ids),
                eos=ids[-1] in trace23.EOS,
                changed_length=len(ids) != len(base),
                changed_output=ids != base,
            )
        )
    delta = comparison(methods)
    paired, samples = paired_stats(keys, windows, tasks, draws)
    delta.update(paired)
    tokens = sum(t["tokens"] for t in tasks)
    return dict(
        cases=len(keys),
        tokens=tokens,
        decode_ids=tokens - len(keys),
        eos=sum(t["eos"] for t in tasks),
        changed_lengths=sum(t["changed_length"] for t in tasks),
        changed_outputs=sum(t["changed_output"] for t in tasks),
        game_windows=sum(w["game_running"] for w in windows),
        methods=methods,
        delta=delta,
        rounds=rounds,
        tasks=tasks,
    ), samples


def verify(raw):
    """Reject inconsistent evidence before computing any comparative statistics."""
    families, counters = validate(raw)
    rng = random.Random(BOOT_SEED)
    draws = [[rng.randrange(len(families)) for _ in families] for _ in range(RESAMPLES)]
    lengths = {}
    for n in TARGETS:
        entry, samples = summarize(raw, families, counters, n, draws)
        lengths[str(n)] = entry
        if n == TARGETS[0]:
            base, reference = entry["delta"]["decode_pct"], samples
        else:
            entry["delta"]["vs128_pp"] = entry["delta"]["decode_pct"] - base
            entry["delta"]["vs128_ci95_pp"] = interval(
                [
                    a - b if a is not None and b is not None else None
                    for a, b in zip(samples, reference)
                ]
            )
    rows = [r for w in raw["windows"] for r in w["responses"]]
    return dict(
        **IDENTITY,
        device=raw["device"],
        driver=raw["driver"],
        cache_bytes=raw["cache_bytes"],
        inputs_sha256=raw["inputs_sha256"],
        game_monitor=raw["game_monitor"],
        families=len(families),
        scalar_requests=len(raw["scalar"]),
        requests=len(rows),
        matched_ids=sum(len(r["ids"]) for r in rows),
        game_windows=sum(w["game_running"] for w in raw["windows"]),
        bootstrap_seed=BOOT_SEED,
        resamples=RESAMPLES,
        lengths=lengths,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(json.loads(args.input.read_bytes())), indent=2, allow_nan=False))
