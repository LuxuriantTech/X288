"""Reconstruct the v2.1 release findings without CUDA or external packages."""

from hashlib import sha256
import json
from math import ceil
import random
from statistics import median

import audit
from audit import valid, read, check_ids, positive
from challenges import cases
from service_audit import audit_service
import math_audit
from speed_bench import METHODS, ORDER_SEED, PASSES, SET_SHA, LIMIT, sequence

LABELS = {
    "scalar": "Scalar",
    "v1": "v1",
    "live": "LiveWidth",
    "adaptive": "New rule only",
    "bank": "X288 v2.1",
}
SPEED = "results/speed-2.1.json"


def replay(prefix, ids, trace):
    """Independently recover the longest recent suffix and the first mismatch."""
    history = prefix + ids[:1]
    pos = 1
    for width, committed, overlap in trace:
        valid(pos < len(ids) and width in (1, 2, 4, 8), "Extra decision")
        if width == 1:
            valid(committed == 1 and overlap == 0, "Scalar step")
        else:
            cur = len(history) - 1
            size, start = 0, 0
            for index in range(cur):
                if history[index] != history[cur]:
                    continue
                count = 1
                while (
                    count < 24 and count <= index and history[index - count] == history[cur - count]
                ):
                    count += 1
                if count >= size:
                    size, start = count, index
            valid(overlap == size, "Suffix length")
            expected = 0
            for i, actual in enumerate(ids[pos : pos + width]):
                draft = history[start + 1 + i % (cur - start)] if size else history[cur]
                expected += 1
                if actual != draft:
                    break
            valid(committed == expected, "First mismatch")
        history.extend(ids[pos : pos + committed])
        pos += committed
    valid(pos == len(ids), "Unfinished verification")


def compare(old, new):
    """Resample whole request pairs, keeping all passes for each question together."""

    def delta(a, b):
        return round((a / b - 1) * 100, 3)

    rng = random.Random(2101)
    draws = []
    for _ in range(2000):
        indices = rng.choices(range(len(old)), k=len(old))
        draws.append(delta(sum(old[i] for i in indices), sum(new[i] for i in indices)))
    draws.sort()
    return dict(
        speed_pct=delta(sum(old), sum(new)),
        ci95=[draws[49], draws[1949]],
        faster=sum(a > b for a, b in zip(old, new)),
        total=len(old),
    )


def score(rows, keys):
    stats = {}
    decode = {}
    count = sum(len(rows[k]["scalar"]["ids"]) - 1 for k in keys)
    for name in LABELS:
        blocks = [
            [rows[k]["scalar"]] if name == "scalar" else [s[name] for s in rows[k]["passes"]]
            for k in keys
        ]
        decode[name] = [sum(x["decode_us"] for x in b) / len(b) for b in blocks]
        walls = sorted(median(x["wall_us"] for x in b) for b in blocks)
        calls = [step for b in blocks for step in b[0]["trace"]]
        stats[name] = dict(
            tps=round(count * 1e6 / sum(decode[name]), 2),
            median_ms=round(median(walls) / 1000, 3),
            p95_ms=round(walls[ceil(len(walls) * 0.95) - 1] / 1000, 3),
            dispatches=len(calls),
            widths=[sum(s[0] == w for s in calls) for w in (1, 2, 4, 8)],
        )
    return dict(
        cases=len(keys),
        decode_ids=count,
        methods=stats,
        versus={m: compare(decode[m], decode["bank"]) for m in LABELS if m != "bank"},
        rule_vs_live=compare(decode["live"], decode["adaptive"]),
        rule_vs_v1=compare(decode["v1"], decode["adaptive"]),
    )


def validate_speed(run, plain):
    q = cases()
    valid(
        sha256(json.dumps(q, sort_keys=True).encode()).hexdigest()
        == SET_SHA
        == run["cases_sha256"],
        "Frozen case digest",
    )
    valid(
        run["model"] == "0.6B"
        and run["revision"] == math_audit.REVISIONS["0.6B"]
        and run["rounds"] == PASSES
        and run["seed"] == ORDER_SEED
        and run["max_tokens"] == LIMIT,
        "Run metadata",
    )
    rows = run["rows"]
    valid(len(rows) == len(q) == 128 and set(rows) == {r["id"] for r in q}, "Request set")
    sizes = {}
    for i, meta in enumerate(q):
        key = meta["id"]
        row = rows[key]
        prefix = row["prefix"]
        sizes.setdefault(len(prefix), key)
        valid(4 <= len(prefix) <= 512 - LIMIT - 6, "Input bounds")
        check_ids(prefix, len(prefix))
        ids = row["scalar"]["ids"]
        check_ids(ids, len(ids))
        valid(
            1 <= len(ids) <= LIMIT
            and not audit.EOS.intersection(ids[:-1])
            and (ids[-1] in audit.EOS or len(ids) == LIMIT),
            "Stop rule",
        )
        audit.check_step(row["scalar"], len(ids), "scalar", True)
        if meta["category"] == "Math":
            valid(
                [prefix, ids] == [plain[key]["plain"]["prefix"], plain[key]["plain"]["ids"]],
                "Math overlap",
            )
        valid(len(row["passes"]) == PASSES, "Missing pass")
        for j, sample in enumerate(row["passes"]):
            valid(
                sample["order"] == sequence(i, j) and set(sample) == set(METHODS) | {"order"},
                "Pass order",
            )
            for name in METHODS:
                trial = sample[name]
                check_ids(trial["ids"], len(ids))
                valid(trial["ids"] == ids, "Scalar mismatch")
                if name in ("adaptive", "bank"):
                    math_audit.check_sample(
                        dict(**trial, prefix=prefix, eos=ids[-1] in audit.EOS, text=""), key
                    )
                else:
                    audit.check_step(trial, len(ids), name, True)
                valid(trial["trace"] == row["passes"][0][name]["trace"], "Nondeterministic trace")
                if not j:
                    replay(prefix, ids, trial["trace"])
            valid(sample["adaptive"]["trace"] == sample["bank"]["trace"], "Changed transfer trace")
    order = sorted(sizes)
    random.Random(ORDER_SEED).shuffle(order)
    valid(len(run["setup"]) == len(order), "Missing lengths")
    for pos, (n, arm) in enumerate(zip(order, run["setup"])):
        valid(
            arm["n"] == n
            and arm["id"] == sizes[n]
            and arm["order"] == (["bank", "v1"] if pos % 2 else ["v1", "bank"]),
            "Setup order",
        )
        for name in arm["order"]:
            item = arm[name]
            valid(
                positive(item["total_us"])
                and positive(item["setup_us"])
                and item["total_us"] > item["setup_us"]
                and item["ids"] == rows[sizes[n]]["scalar"]["ids"],
                "Setup mismatch",
            )
    setup = {"lengths": len(order), "range": [min(order), max(order)]}
    for metric in ("setup_us", "total_us"):
        sample = {name: [x[name][metric] for x in run["setup"]] for name in ("v1", "bank")}
        stats = compare(sample["v1"], sample["bank"])
        stats.update({name: round(median(lst) / 1000, 3) for name, lst in sample.items()})
        setup[metric.replace("_us", "_ms")] = stats
    windows = run["energy"]
    names = ("v1", "live", "bank")
    valid(len(windows) == 9, "Energy count")
    for j, w in enumerate(windows):
        valid(
            w["round"] == j // 3
            and w["method"] == names[(j // 3 + j % 3) % 3]
            and positive(w["seconds"])
            and 0 < w["start_mj"] < w["end_mj"]
            and (not j or w["start_mj"] >= windows[j - 1]["end_mj"]),
            "Energy order",
        )
        valid(
            len(w["ids"]) == 12 and w["tokens"] == 384 and w["ids"] == windows[0]["ids"],
            "Energy work",
        )
        for seq in w["ids"]:
            check_ids(seq, 32)
            valid(not audit.EOS.intersection(seq[:-1]), "Energy termination")
    energy = {}
    for name in names:
        values = [
            round((w["end_mj"] - w["start_mj"]) / 384000, 6) for w in windows if w["method"] == name
        ]
        energy[name] = dict(jpt=median(values), windows=values)
    sets = {"All requests": list(rows)}
    for group in ("Coding", "Conversation", "Math"):
        sets[group] = [r["id"] for r in q if r["category"] == group]
    return dict(
        categories={k: score(rows, keys) for k, keys in sets.items()},
        setup=setup,
        energy=energy,
        eos=sum(r["scalar"]["ids"][-1] in audit.EOS for r in rows.values()),
    )


def build():
    import probe21

    speed = read(SPEED)
    math = []
    for size in math_audit.REVISIONS:
        raw = read(f"results/math-{size}.json")
        valid(raw["model"] == size and raw["device"] == speed["device"], "Math profile")
        result = math_audit.summarize(raw)
        won = lost = 0
        answers = {q["id"]: q["expected"] for q in cases()}
        for key, row in raw["rows"].items():
            for sample in row.values():
                replay(sample["prefix"], sample["ids"], sample["trace"])
            was = row["examples"]["text"].strip() == answers[key]
            now = (
                row["assisted"]["eos"]
                and math_audit.answer(row["assisted"]["text"]) == answers[key]
            )
            won += int(now and not was)
            lost += int(was and not now)
        result.update(gained_vs_examples=won, lost_vs_examples=lost)
        math.append(result)
    return dict(
        device=speed["device"],
        driver=speed["driver"],
        math=math,
        serving=audit_service(read("results/serving-2.1.json"), speed),
        http=probe21.check(read("results/api-2.1.json")),
        **validate_speed(speed, read("results/math-0.6B.json")["rows"]),
    )


def dashboard(data):
    categories = []
    for title, entry in data["categories"].items():
        n = entry["cases"]
        categories.append(
            dict(
                name=title,
                note=(
                    "W12 decode after the first token, up to 48 output IDs. Each of three passes matched scalar on every request. "
                    "Scalar ran once. The new rule runs with standard transfers or with a shared bank and a pinned status copy in v2.1. "
                    "All math prompts in this speed study used ordinary chat."
                ),
                methods=[
                    dict(
                        name=label, tps=entry["methods"][k]["tps"], matches=n, cases=n, joules=None
                    )
                    for k, label in LABELS.items()
                ],
            )
        )
    for count, source in ((384, data), (3072, data["serving"])):
        categories.append(
            dict(
                name=f"GPU energy · {count:,} IDs",
                note=f"Median of three NVML windows per method. Each window produced {count:,} IDs from 12 fixed passages"
                + (" repeated eight times with the larger serving arena. " if count > 384 else ". ")
                + "Includes prefill. Other GPU activity affects the counter. See both window sizes before drawing conclusions.",
                methods=[
                    dict(name=LABELS[k], tps=None, cases=0, matches=None, joules=row["jpt"])
                    for k, row in source["energy"].items()
                ],
            )
        )
    return dict(
        device=f"Qwen3-0.6B on one {data['device']}. The math study also tested 1.7B and 4B.",
        categories=categories,
        math=[
            {k: row[k] for k in ("model", "cases", "plain", "examples", "assisted", "invalid")}
            for row in data["math"]
        ],
    )


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, allow_nan=False))
