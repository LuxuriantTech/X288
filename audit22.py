"""Replay v2.2 decisions and recompute matched speed and board energy."""

from collections import defaultdict
import json
import re
from statistics import median

import audit
from audit import valid, read, positive, check_ids
from audit21 import compare
import campaign22 as spec
import score22
import trace22
import probe21, probe22

LABELS = {
    "v1": "v1",
    "adaptive": "v2.1",
    "width": "Width only",
    "prior": "Width + prior",
    "vector": "v2.2 full",
}
SIZES = ("0.6B", "1.7B", "4B")


def delta(old, new):
    return round(100 * (new / old - 1), 3)


def timing(trial):
    wall, prefill, decode = (trial[k] for k in ("wall_us", "prefill_us", "decode_us"))
    valid(
        positive(wall)
        and positive(prefill)
        and type(decode) in (float, int)
        and 0 <= decode
        and (decode > 0 or len(trial["ids"]) == 1)
        and prefill + decode <= wall + 0.001,
        "Timing boundaries",
    )


def logits(raw):
    valid(len(raw) == 3, "Missing logit probe")
    for row, width in zip(raw, (2, 4, 8)):
        valid(
            row["width"] == width
            and row["base"] == row["vector"]
            and re.fullmatch(r"[a-f0-9]{64}", row["base"]),
            "Aligned logit mismatch",
        )


def summarize_windows(
    windows, plan, prefixes, controls, limit, *, replay=trace22.verify, pairs=None, same=()
):
    """Treat the entire window as the energy unit. Never impute per-prompt energy."""
    valid(len(windows) == len(plan) and len(windows) > 0, "Number of measurements")
    last = 0
    data = defaultdict(list)
    evidence = {}
    costs = defaultdict(lambda: defaultdict(list))
    for sample, (index, arm, order) in zip(windows, plan):
        valid(
            sample["round"] == index and sample["method"] == arm and sample["order"] == order,
            "Window schedule",
        )
        valid(len(order) == len(sample["responses"]), "Missing requests")
        start, end, ns = (sample[k] for k in ("start_mj", "end_mj", "wall_ns"))
        valid(
            all(type(n) is int and n > 0 for n in (start, end, ns)) and last <= start < end,
            "Invalid device interval",
        )
        last = end
        temps = sample["temperatures_c"]
        valid(
            len(temps) == 2 and all(type(t) is int and 0 < t < 130 for t in temps),
            "Temperature metadata",
        )
        count = total = decode = 0
        calls = fallback = extra = 0
        widths = [0] * 4
        for key, trial in zip(order, sample["responses"]):
            ids = trial["ids"]
            valid(ids == controls[key], "Greedy mismatch")
            check_ids(ids, len(controls[key]))
            timing(trial)
            k = (arm, key)
            if k not in evidence:
                info = replay(prefixes[key], ids, trial["trace"], arm, limit)
                evidence[k] = (trial["trace"], info)
            trace, info = evidence[k]
            valid(trace == trial["trace"], "Trace drift")
            calls += info["calls"]
            fallback += info["fallback_calls"]
            extra += info["fallback_extra"]
            for width, _, _ in trace:
                widths[width.bit_length() - 1] += 1
            count += len(ids)
            total += trial["wall_us"]
            decode += trial["decode_us"]
            costs[arm][key].append(trial["decode_us"])
        valid(
            total * 1000 <= ns + 1 and count > len(order) and positive(decode), "Window accounting"
        )
        data[arm].append(
            dict(
                tokens=count,
                decode_ids=count - len(order),
                time_ns=ns,
                decode_us=round(decode, 3),
                energy_mj=end - start,
                dispatches=calls,
                widths=widths,
                fallback_calls=fallback,
                fallback_extra=extra,
            )
        )
    for old, new in same:
        valid(
            all(evidence[old, key] == evidence[new, key] for key in controls),
            "Changed draft decisions",
        )
    if "prior" in data:
        valid(
            all(evidence["prior", key] == evidence["vector", key] for key in controls),
            "Aligned kernel trace mismatch",
        )
    stats = {}
    for arm, records in data.items():
        first = records[0]
        common = {
            k: first[k]
            for k in (
                "tokens",
                "decode_ids",
                "dispatches",
                "widths",
                "fallback_calls",
                "fallback_extra",
            )
        }
        valid(
            all(all(row[k] == v for k, v in common.items()) for row in records),
            "Different window work",
        )
        tps = [r["decode_ids"] * 1e6 / r["decode_us"] for r in records]
        joules = [r["energy_mj"] / 1000 / r["tokens"] for r in records]
        total_ns = sum(r["time_ns"] for r in records)
        stats[arm] = dict(
            **common,
            windows=len(records),
            tps=round(
                first["decode_ids"] * len(records) * 1e6 / sum(r["decode_us"] for r in records), 3
            ),
            jpt=round(sum(joules) / len(joules), 7),
            median_jpt=round(median(joules), 7),
            wall_tps=round(first["tokens"] * len(records) * 1e9 / total_ns, 3),
            tps_by_round=[round(t, 3) for t in tps],
            jpt_by_round=[round(j, 7) for j in joules],
        )
    means = {
        arm: [sum(measures[k]) / len(measures[k]) for k in controls]
        for arm, measures in costs.items()
    }
    comparisons = {}
    if pairs is None:
        pairs = [("v1", "vector")]
    if "prior" in stats:
        pairs.extend(
            [
                ("v1", "width"),
                ("width", "prior"),
                ("prior", "vector"),
                ("adaptive", "vector"),
                ("v1", "prior"),
            ]
        )
    for old, new in pairs:
        left, right = stats[old], stats[new]
        comparisons[new + "_vs_" + old] = dict(
            **compare(means[old], means[new]),
            energy_pct=delta(left["jpt"], right["jpt"]),
            round_speed_pct=[
                delta(a, b) for a, b in zip(left["tps_by_round"], right["tps_by_round"])
            ],
            round_energy_pct=[
                delta(a, b) for a, b in zip(left["jpt_by_round"], right["jpt_by_round"])
            ],
        )
    return dict(
        cases=len(controls), requests=len(plan[0][2]), methods=stats, comparisons=comparisons
    ), means


def validate(raw, size):
    questions, methods = spec.study(size)
    valid(
        raw["model"] == size
        and raw["revision"] == score22.REVISIONS[size]
        and raw["capacity"] == spec.CAPACITY
        and raw["seed"] == spec.SEED
        and raw["limit"] == spec.LIMIT
        and raw["table_sha256"] == spec.TABLE
        and raw["set_sha256"] == spec.FROZEN,
        "Run identity",
    )
    logits(raw["logits"])
    keys = [q["id"] for q in questions]
    valid(
        set(keys) == set(raw["prefixes"]) == set(raw["scalar"])
        and len(keys) == (128 if size == "0.6B" else 48),
        "Request identity",
    )
    refs = {}
    for k in keys:
        prefix = raw["prefixes"][k]
        valid(
            4 <= len(prefix) <= spec.CAPACITY - spec.LIMIT - 6 and prefix[0] == 151644,
            "Prompt length",
        )
        trial = raw["scalar"][k]
        timing(trial)
        trace22.verify(prefix, trial["ids"], trial["trace"], "scalar")
        refs[k] = trial["ids"]
    scores, means = summarize_windows(
        raw["windows"], list(spec.schedule(size)), raw["prefixes"], refs, spec.LIMIT
    )
    scores["eos"] = sum(ids[-1] in audit.EOS for ids in refs.values())
    scores["categories"] = {}
    for c in ("Coding", "Conversation", "Math"):
        group = [i for i, q in enumerate(questions) if q["category"] == c]
        count = sum(len(refs[keys[i]]) - 1 for i in group)
        scores["categories"][c] = dict(
            cases=len(group),
            decode_ids=count,
            tps={m: round(count * 1e6 / sum(means[m][i] for i in group), 3) for m in methods},
        )
    if size == "0.6B":
        fixed = {k: r["prefix"] for k, r in read("holdout/inputs.json").items()}
        ref = raw["historical_scalar"]
        valid(
            set(ref) == set(fixed)
            and len(fixed) == 12
            and all(len(ids) == 32 for ids in ref.values()),
            "Historical controls",
        )
        plan = [
            (i // 2, m, list(fixed) * 8) for i, m in enumerate(("v1", "vector", "vector", "v1"))
        ]
        valid(raw["historical"][0]["start_mj"] >= raw["windows"][-1]["end_mj"], "Counter reset")
        scores["historical"] = summarize_windows(raw["historical"], plan, fixed, ref, 32)[0]
    else:
        valid(raw["historical"] == [], "Unexpected transfer data")
    return scores


def check_integrated(raw, math):
    valid(
        raw["method"] == "vector"
        and raw["model"] == math["model"]
        and raw["revision"] == math["revision"],
        "Integrated profile",
    )
    valid(set(raw["rows"]) == set(math["rows"]), "Integrated questions")
    for key, trial in raw["rows"].items():
        before = math["rows"][key]["assisted"]
        valid(
            trial["prefix"] == before["prefix"] and trial["ids"] == before["ids"],
            "Integrated arithmetic mismatch",
        )
        timing(trial)
        trace22.verify(trial["prefix"], trial["ids"], trial["trace"], "vector")
    return len(raw["rows"])


def check_math(raw):
    stats = score22.summarize(raw)
    for row in raw["rows"].values():
        for trial in row.values():
            trace22.verify(trial["prefix"], trial["ids"], trial["trace"], "adaptive")
    return stats


def build():
    perf = {}
    math = []
    platform = None
    for size in SIZES:
        traffic = read(f"results/traffic22-{size}.json")
        mathdata = read(f"results/arith22-{size}.json")
        if not platform:
            platform = traffic["device"], traffic["driver"]
        valid(
            platform == (traffic["device"], traffic["driver"])
            and mathdata["device"] == platform[0]
            and mathdata["model"] == size,
            "Inconsistent platform",
        )
        perf[size] = validate(traffic, size)
        stats = check_math(mathdata)
        stats["vector_matches"] = check_integrated(read(f"results/vector22-{size}.json"), mathdata)
        math.append(stats)
    return dict(
        device=platform[0],
        driver=platform[1],
        perf=perf,
        math=math,
        math_api=probe22.check(read("results/api-math22.json")),
        api=probe21.check(read("results/api-2.2.json")),
    )


def dashboard(data):
    categories = []
    for size, study in data["perf"].items():
        note = (
            "Five rotations of all 128 fresh prompts with each method. Width only changes block sizing. Width + prior adds the learned draft. The full path also changes memory loads."
            if size == "0.6B"
            else "Two rotations over the first 16 prompts of each category. This smaller check uses 48 of the same questions."
        )
        categories.append(
            dict(
                name=f"Qwen3-{size} · matched runs",
                note=note
                + " Speed excludes prefill. Energy includes prefill. Matches compare whole sequences to scalar W12.",
                methods=[
                    dict(
                        name=LABELS[k],
                        cases=study["cases"],
                        matches=study["cases"],
                        tps=v["tps"],
                        joules=v["jpt"],
                    )
                    for k, v in study["methods"].items()
                ],
            )
        )
    primary = data["perf"]["0.6B"]
    for title, v in primary["categories"].items():
        categories.append(
            dict(
                name=f"0.6B · {title}",
                note="Decode after prefill with ordinary chat. No calculator assistance. Energy is measured across the whole mixed window and cannot be allocated to a single category.",
                methods=[
                    dict(name=LABELS[k], tps=tps, joules=None, matches=v["cases"], cases=v["cases"])
                    for k, tps in v["tps"].items()
                ],
            )
        )
    history = primary["historical"]
    categories.append(
        dict(
            name="0.6B · historical passages",
            note="An additional check with twelve earlier 256-ID prefixes, repeated eight times per window. Two windows per method, 3,072 generated IDs each. Separate from the fresh workload.",
            methods=[
                dict(name=LABELS[k], tps=row["tps"], joules=row["jpt"], matches=12, cases=12)
                for k, row in history["methods"].items()
            ],
        )
    )
    return dict(
        device=f"Single W12 requests on one {data['device']}. The full study uses Qwen3-0.6B. The larger models use a subset.",
        math=[
            {k: v[k] for k in ("model", "cases", "previous", "assisted", "invalid")}
            for v in data["math"]
        ],
        categories=categories,
    )


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
