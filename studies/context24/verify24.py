"""Recompute both inference cohorts and full-parameter training from the raw records."""

import argparse
import json
from pathlib import Path
import random
import statistics
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RESULTS = HERE / "results"
sys.path[:0] = [str(HERE), str(ROOT)]

import analysis24 as a
import source24
import paired24
import train_audit
import graph_audit
from analysis24 import require


def read(name, folder=RESULTS):
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "Duplicate JSON key")
        return data

    return json.loads((folder / name).read_bytes(), object_pairs_hook=unique)


def verify_source(raw, primary):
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
    ):
        require(type(primary[k]) is type(raw[k]) and primary[k] == raw[k], "Source runtime: " + k)
    require(raw["seed"] == source24.SEED, "Source seed")
    manifest = source24.load_inputs()
    for key in ("cases", "prefixes"):
        require(raw[key] == manifest[key], "Frozen source input mismatch")
    sources = {f: (p, s) for f, p, s in source24.sources()}
    keys = {f"{f}-{n}" for f in sources for n in source24.LENGTHS}
    require(
        len(keys) == len(raw["cases"]) == 16
        and keys == set(raw["prefixes"]) == set(raw["scalar"]) == {c["id"] for c in raw["cases"]},
        "Source case IDs",
    )
    for case in raw["cases"]:
        key, f, n = case["id"], case["family"], case["target"]
        intro, file = sources[f]
        prompt, prefix = case["prompt"], raw["prefixes"][key]
        excerpt = prompt[len(intro) :]
        require(
            key == f"{f}-{n}"
            and prompt.startswith(intro)
            and bool(excerpt)
            and file.startswith(excerpt),
            "Code excerpt differs from source",
        )
        require(len(prefix) == n and prefix[0] == 151644, "Source chat length")
        a.replay(prefix, raw["scalar"][key], "scalar")
    plan = list(source24.schedule())
    families = sorted(sources)
    counters = a.validate_windows(raw, families, plan, primary["windows"][-1]["end_mj"])
    rng = random.Random(source24.SEED)
    draws = [[rng.randrange(len(families)) for _ in families] for _ in range(a.RESAMPLES)]
    lengths = {}
    for n in source24.LENGTHS:
        row, samples = a.summarize(raw, families, counters, n, draws, expected_rounds=2)
        lengths[str(n)] = row
        if n == source24.LENGTHS[0]:
            base, reference = row["delta"]["decode_pct"], samples
        else:
            row["delta"].update(
                vs128_pp=row["delta"]["decode_pct"] - base,
                vs128_ci95_pp=a.interval(
                    [
                        x - y if x is not None and y is not None else None
                        for x, y in zip(samples, reference)
                    ]
                ),
            )
    rows = [r for w in raw["windows"] for r in w["responses"]]
    return dict(
        lengths=lengths,
        families=len(families),
        scalar_requests=len(keys),
        requests=len(rows),
        matched_ids=sum(len(r["ids"]) for r in rows),
        game_windows=sum(w["game_running"] for w in raw["windows"]),
        bootstrap_seed=source24.SEED,
        resamples=a.RESAMPLES,
    )


def training_summary(raw):
    stats = train_audit.verify(raw)
    details = []
    observed = 0
    require(type(raw["game_monitor"]) is bool, "Training monitor")
    for pair in raw["pairs"]:
        x, y = sorted(pair["runs"], key=lambda r: r["arm"])
        for r in (x, y):
            require(
                all(type(r[k]) is bool for k in ("game_start", "game_end")), "Training load flag"
            )
            observed += int(r["game_start"] or r["game_end"])
        details.append(
            dict(
                seed=pair["seed"],
                order="".join(r["arm"] for r in pair["runs"]),
                update_ratio=x["seconds"] / y["seconds"],
                complete_ratio=x["complete_seconds"] / y["complete_seconds"],
                energy_pct=a.pct(y["end_mj"] - y["start_mj"], x["end_mj"] - x["start_mj"]),
                baseline_nll=x["val_nll"],
                optimized_nll=y["val_nll"],
            )
        )
    require(raw["game_monitor"] or observed == 0, "Training load attribution")
    stats.update(
        game_runs=observed,
        game_monitor=raw["game_monitor"],
        details=details,
        complete_speedup=statistics.median(d["complete_ratio"] for d in details),
        complete_wins=sum(d["complete_ratio"] > 1 for d in details),
    )
    return stats


def history():
    """Recover the original short-input cohort from the tagged 8B study."""
    archived = read("traffic23-8B.json", ROOT / "results")
    summary = read("summary-2.3.json", ROOT / "results")["perf"]["8B"]
    require(archived["capacity"] == 512, "Prior short-input arena")
    for k in ("bits", "revision", "limit", "table_sha256"):
        require(archived[k] == a.IDENTITY[k], "Historical runtime")
    lengths = list(map(len, archived["prefixes"].values()))
    calls = {}
    for arm in a.ARMS:
        windows = [w for w in archived["windows"] if w["method"] == arm]
        counts = [sum(len(x["trace"]) for x in w["responses"]) for w in windows]
        require(
            len(counts) == 3
            and len(set(counts)) == 1
            and counts[0] == summary["methods"][arm]["dispatches"],
            "Prior call count",
        )
        calls[arm] = counts[0]
    prior = summary["comparisons"]["nova_vs_vector"]
    require(round(a.pct(calls["nova"], calls["vector"]), 3) == prior["dispatch_pct"], "Prior ratio")
    return dict(
        cases=len(lengths),
        minimum=min(lengths),
        maximum=max(lengths),
        capacity=archived["capacity"],
        median=statistics.median(lengths),
        calls=calls,
        cache_bytes=archived["cache_bytes"],
        decode_pct=prior["speed_pct"],
        energy_pct=prior["energy_pct"],
        calls_pct=prior["dispatch_pct"],
    )


def milestone(raw, threshold):
    """Descriptive checks fixed after the pilot, before collecting graph measurements."""
    runs = []
    for pair in raw["pairs"]:
        b, c = sorted(pair["runs"], key=lambda r: r["arm"])

        def first(r):
            return next((v["seconds"] for v in r["checks"] if v["nll"] <= threshold), None)

        runs.append((first(b), first(c)))
    hits = [(b, c) for b, c in runs if b is not None and c is not None]
    full = len(hits) == len(runs)
    return dict(
        nll=threshold,
        matched_hits=len(hits),
        speedup=statistics.median(b / c for b, c in hits) if full else None,
        eager_seconds=statistics.median(b for b, c in hits) if full else None,
        graph_seconds=statistics.median(c for b, c in hits) if full else None,
    )


def compute(folder=RESULTS):
    primary = read("inference.json", folder)
    inference = a.verify(primary)
    other = read("source.json", folder)
    source = verify_source(other, primary)
    paired = paired24.verify(read("paired.json", folder), primary, other["windows"][-1]["end_mj"])
    train = read("train.json", folder)
    training = training_summary(train)
    require(
        primary["driver"] == train["driver"] and primary["device"] == train["gpu"], "GPU identity"
    )
    replay = read("graph.json", folder)
    graph = graph_audit.verify(replay)
    for k in ("gpu", "driver", "torch", "cuda", "python", "corpus", "validation_sha256"):
        require(replay[k] == train[k], "Training environment: " + k)
    graph["game_runs"] = sum(
        r["game_start"] or r["game_end"] for pair in replay["pairs"] for r in pair["runs"]
    )
    graph["game_monitor"] = replay["game_monitor"]
    graph["secondary"] = [milestone(replay, k) for k in (3.0, 2.5)]
    require(
        milestone(replay, graph["target_nll"])["speedup"] == graph["target_speedup"],
        "Primary target ratio",
    )
    for first, second in zip(train["pairs"], replay["pairs"], strict=True):
        require(
            first["seed"] == second["seed"]
            and first["runs"][0]["initial_sha256"] == second["runs"][0]["initial_sha256"],
            "Model initialization across training studies",
        )
    return dict(
        history=history(),
        inference=inference,
        source=source,
        paired=paired,
        training=training,
        graph=graph,
    )


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    )


def render_dashboard(result):
    path = HERE / "dashboard.html"
    start = '<script id="evidence" type="application/json">'
    page = path.read_text(encoding="utf-8")
    require(page.count(start) == 1, "Dashboard template")
    front, rest = page.split(start)
    _, tail = rest.split("</script>", 1)
    payload = canonical(result).replace("<", "\\u003c")
    path.write_text(front + start + payload + "</script>" + tail, encoding="utf-8", newline="\n")


def verify_files(folder, result):
    require(canonical(read("summary.json", folder)) == canonical(result), "Stale summary")
    if folder.resolve() == RESULTS.resolve():
        page = (HERE / "dashboard.html").read_text(encoding="utf-8")
        payload = page.split('<script id="evidence" type="application/json">', 1)[1].split(
            "</script>", 1
        )[0]
        require(canonical(json.loads(payload)) == canonical(result), "Stale dashboard")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=RESULTS)
    parser.add_argument(
        "--write", action="store_true", help="Rebuild the JSON from the audited evidence"
    )
    args = parser.parse_args()
    result = compute(args.folder)
    if args.write:
        (args.folder / "summary.json").write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
        )
        if args.folder.resolve() == RESULTS.resolve():
            render_dashboard(result)
    else:
        verify_files(args.folder, result)
    for study in ("inference", "source"):
        data = result[study]
        print(
            study, data["requests"], "timed responses matched", data["scalar_requests"], "controls"
        )
        for n, r in data["lengths"].items():
            print(
                f"  {n:>4} tokens, decode {r['delta']['decode_pct']:+.2f}%, "
                f"end-to-end {r['delta']['e2e_pct']:+.2f}%, J/token {r['delta']['energy_pct']:+.2f}%"
            )
    t = result["training"]
    g = result["graph"]
    print(f"Replay full run {g['complete_speedup']:.3f}x, paired target hits {g['matched_hits']}/4")
    print(
        f"{t['pairs']} training pairs, {t['parameters']:,} parameters, "
        f"{t['speedup']:.3f}x updates, {t['complete_speedup']:.3f}x full run, "
        f"validation tolerance met = {t['quality_pass']}"
    )
