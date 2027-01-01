"""Verify X288 v2.5.0 results from raw event, response and training records."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import statistics
import tempfile

import protocol25 as spec
import replay25
import serve25
import train_verify25
import idle24
import overview25
from replay25 import read, require

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
PHASES = ("calibrate", "inference", "training", "extended")


def canonical(record):
    return json.dumps(
        record, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def admission(data):
    require(set(data) == set(PHASES), "Incomplete admissions")
    intervals = []
    view = {}
    for phase, record in data.items():
        require(phase == record["phase"], "Wrong admission name")
        idle24.check(record)
        require(
            record["shipping_check"] is True
            and type(record["watch_count"]) is int
            and record["watch_count"] >= 1,
            "Missing application guard",
        )
        times = [datetime.fromisoformat(record[k]) for k in ("started", "finished")]
        require(all(t.utcoffset() is not None for t in times), "Missing offset")
        require(type(record["checks"]) is int and record["checks"] >= 2, "Monitor count")
        intervals.append(times)
        samples = record["preflight"]
        view[phase] = dict(
            checks=record["checks"],
            start=record["started"],
            end=record["finished"],
            max_idle_w=max(r["watts"] for r in samples),
            min_free_mib=min(r["free_mib"] for r in samples),
            peak_idle_pct=max(r["busy_pct"] for r in samples),
            duration=(times[1] - times[0]).total_seconds(),
        )
    intervals.sort()
    require(all(b[0] > a[1] for a, b in zip(intervals, intervals[1:])), "Overlapping GPU work")
    require(
        datetime.fromisoformat(view["calibrate"]["end"])
        < datetime.fromisoformat(view["inference"]["start"]),
        "Late calibration",
    )
    return view


def training(data, steps, guard):
    result = train_verify25.verify(data)
    require(
        result["steps"] == steps and data["game_monitor"] is True and data["boundary_hook"] is True,
        "Unmonitored training or changed budget",
    )
    require(
        all(
            r[k] is False
            for pair in data["pairs"]
            for r in pair["runs"]
            for k in ("game_start", "game_end")
        ),
        "Game during training",
    )
    require(guard["duration"] >= data["campaign_seconds"] - 0.01, "Training exceeds admission")
    series = []
    for i in range(steps // result["interval"] + 1):
        point = {"step": i * result["interval"]}
        for name, arm in (("baseline", "D"), ("optimized", "E")):
            samples = [
                r["checks"][i] for pair in data["pairs"] for r in pair["runs"] if r["arm"] == arm
            ]
            for field in ("nll", "seconds"):
                point[name + "_" + field] = statistics.median(c[field] for c in samples)
        series.append(point)
    result["curves"] = series
    return result


def build(folder):
    admissions = admission(read(folder / "idle.json"))
    raw = read(folder / "inference.json")
    require(raw["decode"].get("finite_keys") is True, "Missing finite-key calibration")
    result = replay25.verify(raw)
    coverage = result["coverage"]
    for field, amount in (
        ("windows", 20),
        ("requests", 208),
        ("scalar_requests", 52),
        ("families", 30),
    ):
        require(coverage[field] == amount, "Invalid paired inference coverage")
    actual = sum(w["wall_ns"] for w in raw["windows"]) / 1e9 + sum(raw["setup_seconds"].values())
    require(admissions["inference"]["duration"] >= actual, "Inference exceeds admission")
    api = serve25.verify(read(folder / "api.json"), raw)
    require(api == 11, "HTTP coverage")
    standard, extended = [read(folder / (phase + ".json")) for phase in ("training", "extended")]
    for field in ("torch", "cuda", "python", "gpu", "driver", "validation_sha256", "corpus"):
        require(standard[field] == extended[field], "Different training environments")
    require(
        standard["gpu"] == raw["device"] and standard["driver"] == raw["driver"],
        "Different hardware",
    )
    t = training(standard, 640, admissions["training"])
    u = training(extended, 1280, admissions["extended"])
    for first, later in zip(standard["pairs"], extended["pairs"], strict=True):
        require(
            first["seed"] == later["seed"]
            and first["runs"][0]["initial_sha256"] == later["runs"][0]["initial_sha256"],
            "Budget initialization mismatch",
        )
    return dict(
        version="2.5.0",
        inference=result,
        http_checks=api,
        training=t,
        extended=u,
        admission=admissions,
    )


def write(p, data):
    p.write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def collect(path):
    quiet = {phase: read(path / phase / "idle.json") for phase in PHASES}
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        write(base / "idle.json", quiet)
        for phase in PHASES[1:]:
            for stem in ["inference", "api"] if phase == "inference" else [phase]:
                f = stem + ".json"
                (base / f).write_bytes((path / phase / f).read_bytes())
        require(
            read(base / "inference.json")["decode"] == read(path / "calibrate" / "calibrate.json"),
            "Calibration mismatch",
        )
        result = build(base)
        RESULTS.mkdir(exist_ok=True)
        for record in base.glob("*.json"):
            (RESULTS / record.name).write_bytes(record.read_bytes())
        return result


def presentation(result, update):
    tag = '<script id="measurements" type="application/json">'
    page = HERE / "dashboard.html"
    content = page.read_text(encoding="utf-8")
    require(content.count(tag) == 1, "Wrong payload count")
    head, rest = content.split(tag)
    prior, tail = rest.split("</script>", 1)
    figure = HERE / "first-token.svg"
    if update:
        figure.write_text(overview25.render(result), encoding="utf-8", newline="\n")
        write(RESULTS / "summary.json", result)
        page.write_text(
            head + tag + canonical(result).replace("<", "\\u003c") + "</script>" + tail,
            encoding="utf-8",
            newline="\n",
        )
    else:
        require(canonical(read(RESULTS / "summary.json")) == canonical(result), "Summary drift")
        require(canonical(json.loads(prior)) == canonical(result), "Dashboard drift")
        require(figure.read_text(encoding="utf-8") == overview25.render(result), "Figure drift")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path, help="Verify then import a separate full campaign")
    p.add_argument(
        "--write", action="store_true", help="Rebuild the checked JSON and embedded data"
    )
    args = p.parse_args()
    measured = collect(args.collect) if args.collect else build(RESULTS)
    presentation(measured, bool(args.collect) or args.write)
    for group in spec.LENGTHS:
        for n, r in measured["inference"][group]["lengths"].items():
            print(
                group,
                n,
                *(
                    f"{key} {r['delta'][key + '_pct']:+.2f}%"
                    for key in ("ttft", "e2e", "decode", "energy")
                ),
            )
    for name in ("training", "extended"):
        m = measured[name]
        print(
            m["steps"],
            f"{m['speedup']:.4f}x",
            f"board energy {-m['energy_saving_pct']:+.2f}%",
            "loss tolerance",
            m["quality_pass"],
        )
    print("Verified 208 responses, 11 HTTP checks, 12 attention plans and 16 full training runs.")
