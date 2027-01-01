"""Reproduce the v2.4.0 tables from the raw GPU evidence, without CUDA or PyTorch."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import statistics
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = HERE / "results"
STUDY = ROOT / "studies/context24"
sys.path[:0] = [str(HERE), str(ROOT), str(STUDY)]

import idle24
import overview
import long24
import replay24
import prefix_verify
import serve24
import training_verify
import analysis24
import paired24
import verify24 as historical
from analysis24 import require
from replay24 import read

PHASES = ("replication", "inference", "training", "extended", "long")


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    )


def admission(data):
    require(set(data) == set(PHASES), "Missing campaign admission")
    windows = []
    for phase, record in data.items():
        require(record["phase"] == phase, "Mixed admission records")
        idle24.check(record)
        windows.append(
            (datetime.fromisoformat(record["started"]), datetime.fromisoformat(record["finished"]))
        )
    windows.sort()
    require(all(b[0] > a[1] for a, b in zip(windows, windows[1:])), "Overlapping GPU campaigns")
    return {
        name: dict(
            checks=row["checks"],
            start=row["started"],
            end=row["finished"],
            peak_idle_pct=max(x["busy_pct"] for x in row["preflight"]),
            max_idle_w=max(x["watts"] for x in row["preflight"]),
            min_free_mib=min(x["free_mib"] for x in row["preflight"]),
        )
        for name, row in data.items()
    }


def replication(folder):
    main = read(folder / "inference.json")
    src = read(folder / "source.json")
    follow = read(folder / "paired.json")
    for raw in (main, src, follow):
        require(raw["game_monitor"] is True, "Missing load monitor")
        require(
            all(w["game_start"] is False and w["game_end"] is False for w in raw["windows"]),
            "Game process detected",
        )
    for name, rows in (("inference", main), ("source", src)):
        prior = read(STUDY / "results" / (name + ".json"), replay24.HISTORY[name])
        require(
            {k: r["ids"] for k, r in rows["scalar"].items()}
            == {k: r["ids"] for k, r in prior["scalar"].items()},
            "Different repeat controls",
        )
    return dict(
        inference=analysis24.verify(main),
        source=historical.verify_source(src, main),
        paired=paired24.verify(follow, main, src["windows"][-1]["end_mj"]),
    )


def training(raw, budget):
    summary = training_verify.verify(raw)
    require(
        summary["steps"] == budget and raw["game_monitor"] and raw["boundary_hook"],
        "Training budget or monitor",
    )
    details = []
    for pair in raw["pairs"]:
        c, d = sorted(pair["runs"], key=lambda r: r["arm"])
        for arm in (c, d):
            require(arm["game_start"] is False and arm["game_end"] is False, "Competing process")
        details.append(
            dict(
                seed=pair["seed"],
                order="".join(r["arm"] for r in pair["runs"]),
                speedup=c["complete_seconds"] / d["complete_seconds"],
                energy_pct=analysis24.pct(d["end_mj"] - d["start_mj"], c["end_mj"] - c["start_mj"]),
                baseline_seconds=c["complete_seconds"],
                optimized_seconds=d["complete_seconds"],
                baseline_nll=c["val_nll"],
                optimized_nll=d["val_nll"],
            )
        )
    curves = []
    for i in range(budget // summary["interval"] + 1):
        row = {"step": i * summary["interval"]}
        for kind, name in (("C", "baseline"), ("D", "optimized")):
            samples = [
                r["checks"][i] for pair in raw["pairs"] for r in pair["runs"] if r["arm"] == kind
            ]
            row[name + "_nll"] = statistics.median(c["nll"] for c in samples)
            row[name + "_seconds"] = statistics.median(c["seconds"] for c in samples)
        curves.append(row)
    summary.update(details=details, curves=curves)
    return summary


def build(folder):
    admission_record = admission(read(folder / "idle.json"))
    main = read(folder / "inference.json")
    source = read(folder / "source.json")
    result = replay24.verify(main, source)
    prefix = read(folder / "prefix.json")
    require(
        prefix["windows"][0]["start_mj"] >= source["windows"][-1]["end_mj"], "Prefix chronology"
    )
    for k in ("cache_bytes", "cache_matrices", "engine_bytes", "optimizer"):
        require(prefix[k] == main[k], "Inconsistent reused engine")
    result["prefix"] = prefix_verify.verify(prefix, main)
    result["long"] = long24.verify(read(folder / "long.json"), main)
    result["http_checks"] = serve24.verify(read(folder / "api.json"), main)
    result["replication"] = replication(folder / "replication")
    previous = read(STUDY / "results/summary.json")["inference"]
    result["shared"] = {
        k: {"decode_pct": row["delta"]["decode_pct"], "energy_pct": row["delta"]["energy_pct"]}
        for k, row in previous["lengths"].items()
    }
    for field in ("device", "driver", "revision", "capacity", "limit", "bits"):
        require(
            main[field] == result["replication"]["inference"][field], "Replica runtime mismatch"
        )
    normal = read(folder / "training.json")
    extended = read(folder / "extended.json")
    for k in ("gpu", "driver", "torch", "cuda", "python", "corpus", "validation_sha256"):
        require(normal[k] == extended[k], "Training environment")
    require(
        normal["gpu"] == main["device"] and normal["driver"] == main["driver"], "Physical device"
    )
    result.update(training=training(normal, 640), extended=training(extended, 1280))
    for first, later in zip(normal["pairs"], extended["pairs"], strict=True):
        require(
            first["seed"] == later["seed"]
            and first["runs"][0]["initial_sha256"] == later["runs"][0]["initial_sha256"],
            "Mismatched paired seed",
        )
    result.update(admission=admission_record, version="2.4.0")
    return result


def import_records(data):
    paths = {
        "replication": ("inference", "source", "paired"),
        "inference": ("inference", "source", "prefix", "api"),
        "training": ("training",),
        "long": ("long",),
        "extended": ("extended",),
    }
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        quiet = {}
        for name, files in paths.items():
            quiet[name] = read(data / name / "idle.json")
            out = base / "replication" if name == "replication" else base
            out.mkdir(exist_ok=True)
            for stem in files:
                content = (data / name / (stem + ".json")).read_bytes()
                (out / (stem + ".json")).write_bytes(content)
        write(base / "idle.json", quiet)
        result = build(base)
        for f in base.rglob("*.json"):
            path = RESULTS / f.relative_to(base)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(f.read_bytes())
        return result


def write(path, payload):
    path.write_text(
        json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )


def presentation(result, update):
    tag = '<script id="measurements" type="application/json">'
    page = HERE / "dashboard.html"
    text = page.read_text(encoding="utf-8")
    require(text.count(tag) == 1, "Dashboard payload")
    head, rest = text.split(tag)
    prior, tail = rest.split("</script>", 1)
    figure = HERE / "first-token.svg"
    if update:
        write(RESULTS / "summary.json", result)
        figure.write_text(overview.render(result), encoding="utf-8", newline="\n")
        page.write_text(
            head + tag + canonical(result).replace("<", "\\u003c") + "</script>" + tail,
            encoding="utf-8",
            newline="\n",
        )
    else:
        require(canonical(read(RESULTS / "summary.json")) == canonical(result), "Summary drift")
        require(canonical(json.loads(prior)) == canonical(result), "Dashboard drift")
        require(figure.read_text(encoding="utf-8") == overview.render(result), "Figure drift")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--collect",
        type=Path,
        help="Import a validated tree of guarded runs and update presentation",
    )
    p.add_argument(
        "--write", action="store_true", help="Rebuild the JSON and embedded dashboard data"
    )
    args = p.parse_args()
    measured = import_records(args.collect) if args.collect else build(RESULTS)
    presentation(measured, bool(args.collect) or args.write)
    for name in ("inference", "source", "long"):
        for n, r in measured[name]["lengths"].items():
            z = r["delta"]
            print(
                name,
                n,
                *(f"{k} {z[k + '_pct']:+.2f}%" for k in ("ttft", "e2e", "decode", "energy")),
            )
    print("Document reuse", measured["prefix"]["delta"])
    for k in ("training", "extended"):
        m = measured[k]
        print(
            k,
            m["steps"],
            f"{m['speedup']:.3f}x",
            f"board energy {-m['energy_saving_pct']:+.2f}%",
            "loss tolerance",
            m["quality_pass"],
        )
    print("Checked the idle replay, API, training and document traces.")
