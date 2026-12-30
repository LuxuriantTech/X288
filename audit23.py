"""Recompute the v2.3 measurements using the Python standard library."""

import json
from hashlib import sha256
from math import ceil
from statistics import median

import audit
from audit import valid, read
from audit22 import delta, timing, logits, summarize_windows
from cache23 import profile, BUDGET, MODELS
import campaign23 as spec
import coach22, draft23, probe21, trace23, probe_project23, long23
from math_audit import REVISIONS

LABELS = {"v1": "v1", "vector": "v2.2", "draft": "Draft only", "nova": "v2.3"}
REV = {**REVISIONS, "8B": "b968826d9c46dd6066d109eabc6255188de91218"}


def replay(prefix, trial, mode):
    timing(trial)
    valid(4 <= len(prefix) <= spec.CAPACITY - spec.LIMIT - 6 and prefix[0] == 151644, "Chat shape")
    return trace23.verify(prefix, trial["ids"], trial["trace"], mode, spec.LIMIT)


def arithmetic(raw, questions):
    keys = {q["id"]: q["expected"] for q in questions if q["category"] == "Math"}
    valid(set(keys) == set(raw["math"]), "Missing calculation")
    previous = assisted = invalid = gained = lost = 0
    for key, expected in keys.items():
        row = raw["math"][key]
        for mode, method in [("scalar", "scalar"), ("assisted", "nova")]:
            replay(row["prefix"], row[mode], method)
        valid(row["scalar"]["ids"] == row["assisted"]["ids"], "Assisted reply mismatch")
        valid(all(type(row[k]) is str for k in ("raw_text", "assisted_text")), "Bad text")
        old = raw["scalar"][key]["ids"][-1] in audit.EOS and row["raw_text"].strip() == expected
        answer = (
            coach22.answer(row["assisted_text"])
            if row["assisted"]["ids"][-1] in audit.EOS
            else None
        )
        new = answer == expected
        previous += old
        assisted += new
        invalid += answer is None
        gained += new and not old
        lost += old and not new
    return dict(
        model=raw["model"],
        cases=len(keys),
        previous=previous,
        assisted=assisted,
        invalid=invalid,
        gained=gained,
        lost=lost,
    )


def validate(raw, size):
    questions, methods = spec.study(size)
    valid(
        raw["model"] == size
        and raw["revision"] == REV[size]
        and raw["bits"] == profile(size)
        and raw["capacity"] == spec.CAPACITY
        and raw["limit"] == spec.LIMIT
        and raw["seed"] == spec.SEED
        and raw["set_sha256"] == spec.FROZEN
        and raw["table_sha256"] == spec.TABLE,
        "Run identity",
    )
    valid(
        0 < raw["weight_bytes"] < raw["engine_bytes"]
        and 0 <= raw["cache_bytes"] <= BUDGET
        and 0 <= raw["cache_matrices"] <= 144,
        "Memory range",
    )
    logits(raw["logits"])
    valid(all(r["base"] == r["nova"] for r in raw["logits"]), "W4 projection mismatch")
    keys = [q["id"] for q in questions]
    valid(
        len(keys) == len(set(keys)) and set(keys) == set(raw["prefixes"]) == set(raw["scalar"]),
        "Request keys",
    )
    refs = {}
    for key in keys:
        trial = raw["scalar"][key]
        replay(raw["prefixes"][key], trial, "scalar")
        refs[key] = trial["ids"]
    pairs = [("vector", "nova")]
    if "draft" in methods:
        pairs.extend([("vector", "draft"), ("draft", "nova")])
    if "v1" in methods:
        pairs.append(("v1", "nova"))
    scores, means = summarize_windows(
        raw["windows"],
        list(spec.schedule(size)),
        raw["prefixes"],
        refs,
        spec.LIMIT,
        replay=trace23.verify,
        pairs=pairs,
        same=[("draft", "nova")] if "draft" in methods else [],
    )
    scores["eos"] = sum(ids[-1] in audit.EOS for ids in refs.values())
    scores["categories"] = {}
    scores["bits"] = profile(size)
    for k in ("cache_bytes", "cache_matrices", "engine_bytes", "weight_bytes"):
        scores[k] = raw[k]
    for category in ("Coding", "Conversation", "Math"):
        group = [i for i, q in enumerate(questions) if q["category"] == category]
        count = sum(len(refs[keys[i]]) - 1 for i in group)
        scores["categories"][category] = dict(
            cases=len(group),
            decode_ids=count,
            tps={m: round(count * 1e6 / sum(means[m][i] for i in group), 3) for m in methods},
        )
    for arm, entry in scores["methods"].items():
        windows = [w for w in raw["windows"] if w["method"] == arm]
        rows = [t for w in windows for t in w["responses"]]
        times = sorted(t["wall_us"] for t in rows)
        first = windows[0]
        counters = [
            replay(raw["prefixes"][k], t, arm) for k, t in zip(first["order"], first["responses"])
        ]
        entry.update(
            requests=len(rows),
            mean_prefill_ms=round(sum(t["prefill_us"] for t in rows) / len(rows) / 1000, 4),
            median_ms=round(median(times) / 1000, 3),
            p95_ms=round(times[ceil(0.95 * len(times)) - 1] / 1000, 3),
            override_calls=sum(c["override_calls"] for c in counters),
            override_extra=sum(c["override_extra"] for c in counters),
            energy_mj=sum(w["end_mj"] - w["start_mj"] for w in windows),
            wall_ns=sum(w["wall_ns"] for w in windows),
            temperatures_c=[w["temperatures_c"] for w in windows],
        )
    for old, new in pairs:
        left, right = [scores["methods"][a] for a in (old, new)]
        change = scores["comparisons"][new + "_vs_" + old]
        change["wall_pct"] = delta(left["wall_tps"], right["wall_tps"])
        change["dispatch_pct"] = delta(left["dispatches"], right["dispatches"])
        # Sensitivity to a few outliers. Remove the three largest absolute time savings.
        diffs = [a - b for a, b in zip(means[old], means[new])]
        keep = sorted(range(len(keys)), key=lambda i: diffs[i], reverse=True)[3:]
        change["without_top_three_pct"] = delta(
            sum(means[new][i] for i in keep), sum(means[old][i] for i in keep)
        )
    return scores, arithmetic(raw, questions)


def build():
    valid(sha256(draft23.gpu_table()).hexdigest() == spec.TABLE, "Draft table checksum")
    perf = {}
    math = []
    api = {}
    platform = None
    for size in MODELS:
        raw = read(f"results/traffic23-{size}.json")
        pair = (raw["device"], raw["driver"])
        valid(platform in (None, pair), "Inconsistent board or driver")
        platform = pair
        perf[size], score = validate(raw, size)
        math.append(score)
        if size in ("0.6B", "8B"):
            api[size] = probe21.check(read(f"results/api23-{size}.json"), size)
    from rtl import check_stop23

    rtl_record = read("results/commit23.json")
    check_stop23.verify(rtl_record)
    valid(
        rtl_record["vectors"]["replayed"]
        == {k: v["methods"]["nova"]["dispatches"] for k, v in perf.items()},
        "Selection replay coverage",
    )
    device_test = read("results/project23.json")
    valid(device_test["device"] == platform[0], "Projection device")
    return dict(
        device=platform[0],
        driver=platform[1],
        perf=perf,
        math=math,
        api=api,
        rtl=rtl_record,
        projections=probe_project23.verify(device_test),
        long=long23.validate(read("results/long23-8B.json"), read("results/traffic23-8B.json")),
        timed=sum(m["requests"] for s in perf.values() for m in s["methods"].values()),
    )


def dashboard(data):
    categories = []
    for size in ("8B", "0.6B", "1.7B", "4B"):
        study = data["perf"][size]
        bits = study["bits"]
        rows = study["methods"]
        cases = study["cases"]
        windows = rows["nova"]["windows"]
        note = f"{windows} rounds of {cases} prompts. "
        if size == "8B":
            note += "Both controllers use W4 layers, W8 vocabulary matrices and K16/V8. "
        if "draft" in rows:
            note += "Draft only adds the learned proposals to the earlier kernels. "
        note += "Speed excludes prefill. Board energy includes prefill. Matches use the same-precision scalar output."

        def methods(values, count, energy=False):
            return [
                dict(
                    name="v2.2 W4 port" if size == "8B" and k == "vector" else LABELS[k],
                    tps=v,
                    matches=count,
                    cases=count,
                    joules=rows[k]["jpt"] if energy else None,
                )
                for k, v in values.items()
            ]

        categories.append(
            dict(
                name=f"Qwen3-{size} · W{bits}",
                note=note,
                methods=methods({k: r["tps"] for k, r in rows.items()}, cases, True),
            )
        )
        if size in ("0.6B", "8B"):
            for name, v in study["categories"].items():
                categories.append(
                    dict(
                        name=f"{size} W{bits} · {name}",
                        note="Ordinary chat on the same questions. The mixed GPU energy window cannot isolate one category.",
                        methods=methods(v["tps"], v["cases"]),
                    )
                )
    study = data["long"]
    categories.insert(
        1,
        dict(
            name="8B W4 · 256-token limit",
            note=f"Follow-up on 12 of the same prompts, four per category. {study['eos']} ended naturally at the higher limit. Two rounds per method.",
            methods=[
                dict(
                    name="v2.2 W4 port" if k == "vector" else "v2.3",
                    tps=v["tps"],
                    joules=v["jpt"],
                    cases=study["cases"],
                    matches=study["cases"],
                )
                for k, v in study["methods"].items()
            ],
        ),
    )
    return dict(
        device=f"Software measured on one {data['device']}. No physical X288 processor was used. Single requests, ordinarily capped at 48 tokens. The 8B test uses half of the 128 prompts. The 1.7B and 4B tests use one quarter.",
        math=[
            {k: v[k] for k in ("model", "cases", "previous", "assisted", "invalid")}
            for v in data["math"]
        ],
        categories=categories,
    )


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
