"""Replay both arms of the changing-question experiment on a CPU."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prefix24 as q
import analysis24 as a
from analysis24 import require, ns, pct
import replay24

INPUT_SHA = "bbceda1000129478a6e75067761f37743f6c4d491e276f135d1d0060da0cab96"
ARMS = ("nova", "reuse")


def inputs():
    bank = replay24.read(q.INPUTS, INPUT_SHA)
    q.verify_inputs(bank)
    return bank


def audit_row(row, key, arm, hit, raw, bank, trace):
    require(type(row["cache_hit"]) is bool and row["cache_hit"] == hit, "Incorrect reuse flag")
    extra = row["lookup_ns"]
    require(
        type(extra) is int
        and extra >= 0
        and (extra > 0) == (arm == "reuse")
        and extra < ns(row, "prefill_us"),
        "Lookup overhead",
    )
    require(row["ids"] == raw["scalar"][key]["ids"], "Greedy mismatch")
    a.replay(bank["prefixes"][key], row, "scalar" if arm == "scalar" else "nova")
    if arm != "scalar":
        require(trace.setdefault(key, row["trace"]) == row["trace"], "Verification drift")


def verify(raw, primary):
    bank = inputs()
    for k in (
        "device",
        "driver",
        "bits",
        "model",
        "revision",
        "capacity",
        "limit",
        "table_sha256",
        "prior_sha256",
        "weight_bytes",
    ):
        require(raw[k] == primary[k] and type(raw[k]) is type(primary[k]), "Document runtime " + k)
    require(
        raw["seed"] == q.SEED
        and raw["target"] == q.N
        and raw["cut"] == q.CUT
        and raw["projection_bytes"] == 36 * 6144 * 2 * q.CUT
        and raw["inputs_sha256"] == INPUT_SHA,
        "Document metadata",
    )
    require(raw["game_monitor"] is True and set(raw["scalar"]) == set(bank["prefixes"]), "Coverage")
    require(
        0 <= raw["cache_bytes"] <= 1 << 30 and 0 <= raw["cache_matrices"] <= 144,
        "Restored weight cache",
    )
    trace = {}
    for k, row in raw["scalar"].items():
        audit_row(row, k, "scalar", False, raw, bank, trace)
    plan = list(q.schedule())
    require(len(raw["windows"]) == len(plan) == 8, "Document window count")
    previous = 0
    data = {name: [] for name in ARMS}
    for w, (r, group, arm, order) in zip(raw["windows"], plan, strict=True):
        require(
            (w["round"], w["group"], w["method"], w["order"], w["target"])
            == (r, group, arm, order, q.N)
            and len(w["responses"]) == len(order) == 16,
            "Document order",
        )
        require(
            all(w[k] is False for k in ("game_running", "game_start", "game_end")),
            "Competing process",
        )
        start, end, wall = (w[k] for k in ("start_mj", "end_mj", "wall_ns"))
        require(
            all(type(x) is int and x > 0 for x in (start, end, wall)) and previous <= start < end,
            "Document energy",
        )
        previous = end
        require(
            len(w["temperatures_c"]) == 2
            and all(type(t) is int and 0 < t < 130 for t in w["temperatures_c"]),
            "Temperature",
        )
        taken = 0
        key = None
        for i, (k, row) in enumerate(zip(order, w["responses"], strict=True)):
            prefix = bank["prefixes"][k][: q.CUT]
            repeat = prefix == key
            require(repeat == (i % 4 != 0), "Document reuse order")
            key = prefix
            audit_row(row, k, arm, repeat and arm == "reuse", raw, bank, trace)
            taken += ns(row, "wall_us")
        require(taken <= wall, "Invalid window overrun")
        data[arm].append(w)

    def metrics(windows):
        rows = [row for w in windows for row in w["responses"]]
        tokens = sum(len(r["ids"]) for r in rows)
        energy = sum(w["end_mj"] - w["start_mj"] for w in windows)
        mean = lambda group: sum(ns(r, "prefill_us") for r in group) / len(group) / 1e6
        return dict(
            ttft_ms=mean(rows),
            tokens=tokens,
            decode_tps=(tokens - len(rows)) * 1e9 / sum(ns(r, "decode_us") for r in rows),
            e2e_tps=tokens * 1e9 / sum(w["wall_ns"] for w in windows),
            j_per_id=energy / 1000 / tokens,
            hit_ms=mean([x for i, x in enumerate(rows) if i % 4]),
            miss_ms=mean(rows[::4]),
            lookup_us=sum(r["lookup_ns"] for r in rows) / len(rows) / 1000,
        )

    def compare(stats):
        return {
            k + "_pct": pct(stats["reuse"][v], stats["nova"][v])
            for k, v in (
                ("ttft", "ttft_ms"),
                ("decode", "decode_tps"),
                ("e2e", "e2e_tps"),
                ("energy", "j_per_id"),
                ("hit", "hit_ms"),
                ("miss", "miss_ms"),
            )
        }

    methods = {arm: metrics(ws) for arm, ws in data.items()}
    rounds = [
        compare({arm: metrics([w for w in ws if w["round"] == i]) for arm, ws in data.items()})
        for i in range(2)
    ]
    return dict(
        methods=methods,
        delta=compare(methods),
        rounds=rounds,
        hits=48,
        misses=16,
        cache_mib=raw["projection_bytes"] // 2**20,
        requests=128,
        scalar_requests=32,
        matched_ids=sum(m["tokens"] for m in methods.values()),
        target=q.N,
        cut=q.CUT,
        cache_bytes=raw["cache_bytes"],
    )
