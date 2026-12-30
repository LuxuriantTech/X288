"""Cross-check a stream in case order, LRU hits, timing and longer energy windows."""

from statistics import median
from audit import valid, positive, EOS
from challenges import cases
from serving_bench import ARMS, CAPS, ENERGY, LOOPS, BUDGET


def audit_service(run, base):
    valid(
        run["model"] == base["model"]
        and run["driver"] == base["driver"]
        and run["device"] == base["device"]
        and BUDGET == base["max_tokens"],
        "Serving metadata",
    )
    streams = run["streams"]
    valid(len(streams) == 9, "Stream count")
    q = cases()
    readings = {arm: [] for arm in ARMS}
    hits = {}
    for i, stream in enumerate(streams):
        name = stream["arm"]
        valid(
            name == ARMS[(i // 3 + i % 3) % 3] and len(stream["requests"]) == len(q),
            "Arm or sample count",
        )
        cap = CAPS[ARMS.index(name)]
        order = []
        elapsed = []
        for j, (meta, row) in enumerate(zip(q, stream["requests"])):
            key = meta["id"]
            valid(row["id"] == key and positive(row["wall_us"]), "Stream order or timing")
            ref = base["rows"][key]
            n = len(ref["prefix"])
            ids = ref["scalar"]["ids"]
            valid(row["hit"] is (n in order) and row["prompt_tokens"] == n, "LRU state")
            if n in order:
                order.remove(n)
            order.append(n)
            order = order[-cap:]
            valid(
                row["completion_tokens"] == len(ids)
                and row["finish_reason"] == ("stop" if ids[-1] in EOS else "length")
                and type(row["text"]) is str
                and streams[0]["requests"][j]["text"] == row["text"],
                "Serving response",
            )
            elapsed.append(row["wall_us"])
        hits[name] = sum(x["hit"] for x in stream["requests"])
        readings[name].append(elapsed)
    stats = {}
    for arm, values in readings.items():
        seconds = [round(sum(v) / 1e6, 6) for v in values]
        per_case = sorted(median(v) / 1000 for v in zip(*values))
        stats[arm] = dict(
            hits=hits[arm],
            seconds=seconds,
            pooled_ms=round(sum(seconds) * 1000 / (3 * len(q)), 3),
            median_ms=round(median(per_case), 3),
            p95_ms=round(per_case[121], 3),
        )
    energy = run["energy"]
    valid(len(energy) == 9, "Power follow-up count")
    groups = {m: [] for m in ENERGY}
    for i, w in enumerate(energy):
        name = w["method"]
        valid(
            name == ENERGY[(i // 3 + i % 3) % 3]
            and i // 3 == w["round"]
            and positive(w["seconds"])
            and w["end_mj"] > w["start_mj"] > 0
            and (not i or w["start_mj"] >= energy[i - 1]["end_mj"]),
            "Power follow-up order",
        )
        valid(
            w["tokens"] == LOOPS * 384 and w["ids"] == base["energy"][0]["ids"] * LOOPS,
            "Long-window workload",
        )
        groups[name].append(round((w["end_mj"] - w["start_mj"]) / (w["tokens"] * 1000), 6))
    return dict(
        streams=stats,
        energy={name: dict(windows=values, jpt=median(values)) for name, values in groups.items()},
    )
