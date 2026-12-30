"""Reconstruct the public metrics and independently validate each commit trace. Standard library only."""

import argparse
from hashlib import sha256
import json, math
from pathlib import Path
from statistics import median, mean
from replay import check, digest, trials, ids_ok

ROOT = Path(__file__).resolve().parent
SEEDS = (10101, 10102, 10103)
METHODS = ("w12", "v1", "w4", "w4reuse")
SIZES = (128, 1024, 4096, 16384)


def hashed(path):
    return sha256((ROOT / path).read_bytes()).hexdigest()


def load(path):
    def invalid(_):
        raise ValueError("Nonfinite JSON")

    return json.loads((ROOT / path).read_bytes(), parse_constant=invalid)


def positive(v):
    return type(v) in (float, int) and math.isfinite(v) and v > 0


def check_time(x):
    check(
        all(positive(x[k]) for k in ("prefill_us", "decode_us", "wall_us"))
        and x["wall_us"] >= x["prefill_us"] + x["decode_us"] - 0.01,
        "Timing scope",
    )


def manifest():
    entries = {}
    for line in (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        h, f = line.split("  ", 1)
        check(
            f not in entries and not Path(f).is_absolute() and ".." not in Path(f).parts,
            "Manifest path",
        )
        entries[f] = h
    disk = {
        p.relative_to(ROOT).as_posix()
        for p in ROOT.rglob("*")
        if p.is_file()
        and p != ROOT / "SHA256SUMS"
        and not {".git", "__pycache__", ".ruff_cache", ".pytest_cache"}.intersection(p.parts)
    }
    check(disk == set(entries), "Release file set changed")
    for f, h in entries.items():
        check(hashed(f) == h, "Hash mismatch " + f)
    print("Verified", len(entries), "files")


def case(row, n, count, rounds, methods):
    check(
        row["length"] == n
        and row["count"] == count
        and row["rounds"] == rounds
        and ids_ok(row["prefix"], n)
        and set(row["paths"]) == set(methods),
        "Protocol shape",
    )
    check(
        len(row["order"]) == rounds and all(sorted(t) == sorted(methods) for t in row["order"]),
        "Draw order",
    )
    for name, p in row["paths"].items():
        ids = p["ids"]
        check(ids_ok(ids, count) and len(p["samples"]) == rounds, "Timing or ID length")
        for r in p["samples"]:
            check_time(r)
            check(r["ids_sha256"] == digest(ids), "Timing replay")
        if name in ("v1", "w4reuse"):
            check(ids == row["paths"]["w12" if name == "v1" else "w4"]["ids"], "Verified IDs")
            list(trials(row["prefix"], ids, p["trace"]))
        else:
            check(not p["trace"], "Unexpected proposals")
        if n == 1024:
            e = p["energy"]
            check(
                e["requests"] == 12
                and e["ids_sha256"] == digest(ids)
                and e["stop_mj"] > e["start_mj"] >= 0
                and positive(e["seconds"]),
                "Energy boundary",
            )


def summarize_time(entries, count):
    d = dict(outputs=count)
    for k in ("wall_us", "prefill_us", "decode_us"):
        totals = [median(s[k] for s in e["samples"]) for e in entries]
        d[k] = median(totals)
        if k == "decode_us":
            d["rates"] = [1e6 * (count - 1) / v for v in totals]
    d["decode_tps"] = 1e6 * (count - 1) / d["decode_us"]
    d["wall_tps"] = 1e6 * count / d["wall_us"]
    d["calls"] = sum(j if b == 1 else 1 for b, j, _ in entries[0]["trace"]) or count - 1
    d["tokens_per_call"] = (count - 1) / d["calls"]
    if "energy" in entries[0]:
        windows = [e["energy"] for e in entries]
        joules = [(e["stop_mj"] - e["start_mj"]) / 1000 for e in windows]
        d["j_per_token"] = [v / (e["requests"] * count) for e, v in zip(windows, joules)]
        d["watts"] = [v / e["seconds"] for e, v in zip(windows, joules)]
    return d


def holdout(table, runs, ref):
    metrics = {}
    for m in METHODS:
        rows = [table[k][m] for k in ref]
        sequences = [(runs[0][k]["paths"][m]["ids"], d["greedy"]) for k, d in ref.items()]
        for _, v in sequences:
            check(ids_ok(v, 32), "Holdout reference")
        metrics[m] = dict(
            decode_tps=31e6 * len(rows) / sum(x["decode_us"] for x in rows),
            request_tps=32e6 * len(rows) / sum(x["wall_us"] for x in rows),
            median_wall_ms=median(x["wall_us"] for x in rows) / 1000,
            exact=sum(x == y for x, y in sequences),
            common_prefix=sum(
                next((j for j, (a, b) in enumerate(zip(x, y)) if a != b), 32) for x, y in sequences
            ),
            wins_vs_w4=sum(table[k][m]["decode_us"] < table[k]["w4"]["decode_us"] for k in ref),
            calls=sum(x["calls"] for x in rows),
        )
    return metrics


def timing_inputs(tune, target, ref):
    runs = []
    samples = 0
    inputs = load("holdout/inputs.json")
    summary = load("holdout/summary.json")
    check(
        len(ref) == 12
        and set(inputs) == set(ref)
        and summary["revision"] == target
        and summary["records_sha256"] == hashed("holdout/records.json")
        and all(hashed("holdout/" + p) == h for p, h in summary["frozen_sha256"].items()),
        "Holdout digest",
    )
    for seed in SEEDS:
        raw = load(f"results/run-{seed}.json")
        check(
            raw["seed"] == seed
            and raw["device"] == tune["device"]
            and raw["libraries"] == tune["libraries"]
            and raw["revision"] == target
            and raw["holdout_sha256"] == hashed("holdout/inputs.json")
            and raw["tuning_sha256"] == hashed("results/tuning.json")
            and raw["capacity"] == 16512,
            "Platform or model",
        )
        rows = raw["cases"]
        check(set(rows) == set(ref) | {"sky"} | {f"station_{n}" for n in SIZES}, "Case set")
        for name, row in rows.items():
            if name in ref:
                check(
                    row["prefix"] == ref[name]["prefix"] == inputs[name]["prefix"],
                    "Held-out prefix",
                )
                case(row, 256, 32, 3, METHODS)
            elif name == "sky":
                case(row, 23, 128, 5, METHODS[:3])
            else:
                n = int(name.split("_")[1])
                case(row, n, 65, 3 if n == 16384 else 5, METHODS)
            for m, p in row["paths"].items():
                samples += len(p["samples"])
                if runs:
                    v = runs[0][name]["paths"][m]
                    check(
                        v["ids"] == p["ids"]
                        and v["trace"] == p["trace"]
                        and runs[0][name]["prefix"] == row["prefix"],
                        "Cross-process mismatch",
                    )
        runs.append(rows)
    table = {
        k: {m: summarize_time([x[k]["paths"][m] for x in runs], v["count"]) for m in v["paths"]}
        for k, v in runs[0].items()
    }
    return table, runs, samples


def fidelity(raw, device):
    ref = load("oracle/records.json")
    check(
        raw["device"] == device
        and raw["records_sha256"] == hashed("oracle/records.json")
        and set(ref) == set(raw["cases"])
        and len(ref) == 12,
        "Teacher references",
    )
    metrics = {}
    for m in ("w12kv8", "w4kv6"):
        direct = identical = 0
        scores = []
        for name, c in ref.items():
            row = raw["cases"][name][m]
            check(
                ids_ok(row["ids"], 64)
                and len(row["scores"]) == 16
                and row["ids"][0] == row["scores"][0]["token"],
                "Quality sequence",
            )
            check(
                set(row["trials"]) == {"2", "4", "8"}
                and set(row["generations"]) == {"2", "4", "8", "auto"},
                "Widths",
            )
            for x in row["trials"].values():
                check(
                    x["sha256"] == row["sha256"]
                    and x["different_bits"] == x["different_top"] == x["max_abs"] == 0,
                    "Logit identity",
                )
            for width, v in row["generations"].items():
                check(v["ids"] == row["ids"], "Free generation drift")
                list(
                    trials(
                        c["prefix"], v["ids"], v["trace"], width if width == "auto" else int(width)
                    )
                )
                identical += 1
            for expected, score in zip(c["top1"], row["scores"]):
                check(
                    ids_ok([score["token"]], 1)
                    and 0 <= score["overlap"] <= 5
                    and all(
                        math.isfinite(score[f]) and score[f] >= -1e-10
                        for f in ("rms", "max_abs", "kl", "nll", "reference_nll")
                    ),
                    "Nonfinite score",
                )
                direct += int(expected == score["token"])
                scores.append(score)
        metrics[m] = dict(
            teacher_rows=len(scores),
            top1=direct,
            exact_free=identical,
            logits=len(scores) * 151936,
            mean_kl=mean(x["kl"] for x in scores),
            max_kl=max(x["kl"] for x in scores),
        )
    return metrics


def batch_metrics(raw, runs, held):
    out = {}
    check(
        raw["names"] == list(held)[:8] and set(raw["results"]) == {"1", "2", "4", "8"},
        "Batch coverage",
    )
    for size, paths in raw["results"].items():
        b = int(size)
        row = out[size] = {}
        for m, source in (("w12kv8", "w12"), ("w4kv6", "w4")):
            item = paths[m]
            ids = [runs[0][k]["paths"][source]["ids"] for k in raw["names"]]
            check(
                ids == raw["ids"][m] and item["ids_sha256"] == [digest(v) for v in ids],
                "Stream isolation",
            )
            check(
                len(item["passes"]) == 5 and all(len(block) == 8 // b for block in item["passes"]),
                "Batch trials",
            )
            for block in item["passes"]:
                for s in block:
                    check_time(s)

            def value(k):
                return median(sum(s[k] for s in block) for block in item["passes"])

            row[m] = dict(
                aggregate_tps=8 * 31e6 / value("decode_us"),
                per_stream_tps=8 * 31e6 / value("decode_us") / b,
                wall_tps=8 * 32e6 / value("wall_us"),
            )
    return out


def tasks():
    gpu = load("results/lookup.json")
    cpu = load("results/lookup_cpu.json")
    check(
        cpu["lookup_sha256"] == hashed("results/lookup.json")
        and len(gpu["cases"]) == len(cpu["cases"]) == 16
        and cpu["revision"] == gpu["revision"],
        "Task identity",
    )
    rows = gpu["cases"]
    for i, (r, c) in enumerate(zip(rows, cpu["cases"])):
        check(
            c["index"] == i and len(r["ids"]) in (193, 765) and set(r["responses"]) == set(METHODS),
            "Task format",
        )
        for v in [c, *r["responses"].values()]:
            check(
                ids_ok(v["ids"], 8) and v["correct"] == (r["expected"] == v["output"]),
                "Exact answer",
            )
        for m, source in (("v1", "w12"), ("w4reuse", "w4")):
            check(r["responses"][m] == r["responses"][source], "Task replay")
    return dict(
        cpu=sum(x["correct"] for x in cpu["cases"]),
        same_visible=sum(
            c["output"] == r["responses"]["v1"]["output"] for c, r in zip(cpu["cases"], rows)
        ),
        **{m: sum(r["responses"][m]["correct"] for r in rows) for m in METHODS},
    )


def hardware():
    rtl = load("results/rtl.json")
    commit = load("results/commit.json")
    check(
        rtl["codes"] == 4096
        and rtl["faults"] == 9
        and rtl["checkpoint"]["weights"] == 595984384
        and rtl["checkpoint"]["max_abs"] <= 2**-22,
        "Reader evidence",
    )
    check(
        commit["masks"] == 7680
        and commit["invalid"] == 196
        and commit["replayed"] == 728
        and commit["total"] == commit["masks"] + commit["invalid"] + commit["replayed"],
        "Commit cases",
    )
    for x in (commit, rtl):
        check(sum(x["cell_types"].values()) == x["generic_cells"], "Synthesis")
    d = load("results/verify_gpu.json")
    check(
        d["w12_codes"] == 4096
        and d["requests"]["boundary_rejections"] == 5
        and len(d["projections"]) == 81
        and len({(a["mode"], a["k"], a["threads"], a["vec"]) for a in d["projections"]}) == 81,
        "GPU diagnostics",
    )
    edges = load("results/device_edges.json")
    check(
        edges["device"] == d["requests"]["device"]
        and edges["tail_comparisons"] == 96
        and edges["short"] == 1
        and edges["rejections"] == 20
        and edges["overlap"] == 4
        and len(edges["trials"]) == 24,
        "Device edge checks",
    )
    return dict(
        reader=rtl, commit=commit, tail_checks=edges["tail_comparisons"], guards=edges["rejections"]
    )


def summary():
    ref = load("holdout/records.json")
    t = load("results/tuning.json")
    rev = load("oracle/summary.json")["revision"]
    timings, runs, samples = timing_inputs(t, rev, ref)
    check(samples == 693, "Sample count")
    return dict(
        revision=rev,
        device=t["device"],
        libraries=t["libraries"],
        samples=samples,
        timings=timings,
        holdout=holdout(timings, runs, ref),
        batch=batch_metrics(load("results/batch.json"), runs, ref),
        fidelity=fidelity(load("results/fidelity.json"), t["device"]),
        lookup=tasks(),
        hardware=hardware(),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", action="store_true")
    p.add_argument("--write", type=Path)
    args = p.parse_args()
    if args.manifest:
        manifest()
    s = summary()
    if args.write:
        args.write.write_text(
            json.dumps(s, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
        )
    else:
        check(s == load("results/summary.json"), "Reconstructed summary differs")
    print("Verified", s["samples"], "timed single-stream requests")
    print("Frozen suite", {m: round(v["decode_tps"], 1) for m, v in s["holdout"].items()})
    print("Whole-stream matches to CPU", {m: v["exact"] for m, v in s["holdout"].items()})
