"""Exploratory request-level crossover to reduce exposure to load drift."""

from pathlib import Path
import random
from time import perf_counter_ns

SEED = 240134
LENGTHS = (128, 2048)
ROUNDS = 2


def schedule(cases):
    families = sorted({q["family"] for q in cases})
    if len(families) != 16:
        raise ValueError("Unexpected family count")
    for r in range(ROUNDS):
        sequence = families.copy()
        random.Random(SEED + r).shuffle(sequence)
        for group in range(4):
            order = []
            for family in sequence[4 * group : 4 * group + 4]:
                j = families.index(family)
                for n in LENGTHS[:: -1 if (r + j) % 2 else 1]:
                    arms = ("vector", "nova")
                    if (r + j + (n == 2048)) % 2:
                        arms = arms[::-1]
                    for arm in arms:
                        order.append([f"{family}-{n}", arm])
            yield r, group, order


def collect(graphs, primary, meter, path: Path, monitor):
    from bench24 import competing_task
    from live import complete
    from scale import write

    data = {
        k: primary[k]
        for k in (
            "model",
            "revision",
            "device",
            "driver",
            "bits",
            "capacity",
            "limit",
            "table_sha256",
            "prior_sha256",
            "game_monitor",
            "cache_bytes",
            "inputs_sha256",
        )
    }
    data.update(seed=SEED, windows=[])
    prefixes = primary["prefixes"]
    for r, group, order in schedule(primary["cases"]):
        first = competing_task(monitor)
        c0 = meter.temperature()
        before = meter.mj()
        clock = perf_counter_ns()
        responses = []
        for key, arm in order:
            prefix = prefixes[key]
            responses.append(complete(graphs[len(prefix), arm], prefix, data["limit"], arm))
        elapsed = perf_counter_ns() - clock
        after = meter.mj()
        c1 = meter.temperature()
        last = competing_task(monitor)
        row = dict(
            round=r,
            group=group,
            order=order,
            responses=responses,
            wall_ns=elapsed,
            game_start=first,
            game_end=last,
            temperatures_c=[c0, c1],
            start_mj=before,
            end_mj=after,
        )
        data["windows"].append(row)
        write(path.with_suffix(".partial"), data)
        if after <= before or any(
            y["ids"] != primary["scalar"][key]["ids"]
            for (key, _), y in zip(order, responses, strict=True)
        ):
            raise ValueError("Crossover timing or token mismatch")
        print("Crossover", r, group, round(elapsed / 1e9, 2), "seconds", flush=True)
    write(path, data)
    path.with_suffix(".partial").unlink(missing_ok=True)


def verify(raw, primary, previous):
    import analysis24 as a
    from analysis24 import require

    for k in (
        "model",
        "revision",
        "device",
        "driver",
        "bits",
        "capacity",
        "limit",
        "table_sha256",
        "prior_sha256",
        "game_monitor",
        "cache_bytes",
        "inputs_sha256",
    ):
        require(
            type(primary[k]) is type(raw[k]) and primary[k] == raw[k], "Crossover runtime: " + k
        )
    plan = list(schedule(primary["cases"]))
    require(raw["seed"] == SEED and len(raw["windows"]) == len(plan) == 8, "Crossover schedule")
    rows = {}
    traces = {
        (k, w["method"]): r["trace"]
        for w in primary["windows"]
        for k, r in zip(w["order"], w["responses"], strict=True)
    }
    shared = 0
    for w, (r, group, order) in zip(raw["windows"], plan, strict=True):
        require(
            (w["round"], w["group"], w["order"]) == (r, group, order)
            and len(w["responses"]) == len(order) == 16,
            "Crossover order",
        )
        require(all(type(w[k]) is bool for k in ("game_start", "game_end")), "Crossover load flag")
        shared += int(w["game_start"] or w["game_end"])
        start, end, wall = (w[k] for k in ("start_mj", "end_mj", "wall_ns"))
        require(
            all(type(u) is int and u > 0 for u in (start, end, wall)) and previous <= start < end,
            "Crossover meter",
        )
        previous = end
        require(
            len(w["temperatures_c"]) == 2
            and all(type(t) is int and 0 < t < 130 for t in w["temperatures_c"]),
            "Crossover temperatures",
        )
        spent = 0
        for (key, arm), trial in zip(order, w["responses"], strict=True):
            require(trial["ids"] == primary["scalar"][key]["ids"], "Crossover output")
            a.replay(primary["prefixes"][key], trial, arm)
            require(trial["trace"] == traces[key, arm], "Crossover decisions")
            spent += a.ns(trial, "wall_us")
            rows[r, key, arm] = trial
        require(spent <= wall, "Crossover clock")
    require(len(rows) == 128 and (not shared or raw["game_monitor"]), "Crossover completeness")
    families = sorted({q["family"] for q in primary["cases"]})
    rng = random.Random(SEED)
    draws = [[rng.randrange(len(families)) for _ in families] for _ in range(a.RESAMPLES)]
    result = {}
    for n in LENGTHS:
        keys = [f"{f}-{n}" for f in families]
        tasks = [
            dict(family=f, tokens=len(primary["scalar"][key]["ids"]))
            for f, key in zip(families, keys)
        ]
        windows = [
            dict(method=arm, round=r, order=keys, responses=[rows[r, k, arm] for k in keys])
            for r in range(ROUNDS)
            for arm in a.ARMS
        ]
        delta, samples = a.paired_stats(keys, windows, tasks, draws)
        if n == LENGTHS[0]:
            reference = samples
        else:
            delta["vs128_ci95_pp"] = a.interval(
                [
                    x - y if x is not None and y is not None else None
                    for x, y in zip(samples, reference)
                ]
            )

        def metrics(arm, rounds):
            trials = [rows[r, k, arm] for r in rounds for k in keys]
            tokens = sum(len(t["ids"]) for t in trials)
            return dict(
                decode_tps=(tokens - len(trials)) * 1e9 / sum(a.ns(t, "decode_us") for t in trials),
                request_tps=tokens * 1e9 / sum(a.ns(t, "wall_us") for t in trials),
                ttft_ms=sum(a.ns(t, "prefill_us") for t in trials) / len(trials) / 1e6,
            )

        methods = {arm: metrics(arm, range(ROUNDS)) for arm in a.ARMS}
        for label, metric in (
            ("decode", "decode_tps"),
            ("request", "request_tps"),
            ("ttft", "ttft_ms"),
        ):
            delta[label + "_pct"] = a.pct(methods["nova"][metric], methods["vector"][metric])
        pairs = [
            a.pct(metrics("nova", [r])["decode_tps"], metrics("vector", [r])["decode_tps"])
            for r in range(ROUNDS)
        ]
        delta["pair_wins"] = sum(
            a.ns(rows[r, k, "nova"], "decode_us") < a.ns(rows[r, k, "vector"], "decode_us")
            for r in range(ROUNDS)
            for k in keys
        )
        result[str(n)] = dict(delta=delta, methods=methods, round_decode_pct=pairs, tasks=tasks)
    return dict(
        lengths=result,
        families=len(families),
        requests=len(rows),
        game_windows=shared,
        matched_ids=sum(len(x["ids"]) for x in rows.values()),
        bootstrap_seed=SEED,
        resamples=a.RESAMPLES,
    )
