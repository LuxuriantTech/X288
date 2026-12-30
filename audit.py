"""Recompute the evidence using CPython only. No driver, model, network or GPU is required."""

import argparse, collections, hashlib, json, math, random, re
from pathlib import Path
from statistics import median
from adaptive import LiveWidth, Adaptive
from workloads import cases, transfer, instruction_cases
from retrieval import fixtures

ROOT = Path(__file__).resolve().parent
MODES = ("scalar", "v1", "live")
FIXED = ("scalar", "v1", "v2")
SIZES = ("0.6B", "1.7B", "4B", "8B")
EOS = {151643, 151645}


def read(name):
    return json.loads((ROOT / name).read_bytes())


def valid(ok, why):
    if not ok:
        raise ValueError(why)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def check_ids(ids, count):
    valid(len(ids) == count and all(type(i) is int and 0 <= i < 151936 for i in ids), "Token IDs")


def check_step(row, n, mode, live, horizon=48):
    t, p, d = row["wall_us"], row["prefill_us"], row["decode_us"]
    valid(all(positive(x) for x in (t, p, d)) and t >= p + d - 0.01, "Timing boundary")
    seq = row["trace"]
    if not live and mode == "scalar":
        valid(not seq, "Unexpected scalar trace")
        return
    left = n - 1
    recent = False
    pilot = Adaptive()
    online = LiveWidth()
    for b, c, h in seq:
        allowed = left + horizon - n if live else left
        valid(
            type(b) is int
            and type(c) is int
            and type(h) is int
            and 0 <= h <= 24
            and (b != 1 or h == 0)
            and 1 <= c <= left,
            "Invalid trace",
        )
        if mode == "v2":
            width, burst = pilot.choose(left)
            valid(width == b and (b != 1 or c == burst), "Pilot width")
            pilot.observe(b, c)
        else:
            width = (
                online.choose(allowed)
                if mode == "live"
                else 1
                if mode == "scalar"
                else min(8 if recent else 4, 8 if allowed > 4 else 4 if allowed > 2 else 2)
            )
            valid(b == width and c <= width, "Unexpected live width")
            if mode == "live":
                online.observe(b, c)
        recent = c == b
        left -= c
    valid(left == 0, "Trace length")


def concentration(times):
    ordered = sorted(((a - b, k, a, b) for k, (a, b) in times.items()), reverse=True)
    total = sum(x[0] for x in ordered)
    top = sum(x[0] for x in ordered[:3])
    return dict(
        order=[x[1] for x in ordered],
        top_us=top,
        saved_us=total,
        share=top / total,
        wins=sum(x[0] > 0 for x in ordered),
        ratio=sum(x[2] for x in ordered) / sum(x[3] for x in ordered),
        tail_ratio=sum(x[2] for x in ordered[3:]) / sum(x[3] for x in ordered[3:]),
        minimum=min(x[2] / x[3] for x in ordered),
        maximum=max(x[2] / x[3] for x in ordered),
        top_quarter=sum(x[0] for x in ordered[: len(ordered) // 4]) / total,
        tail_quarter_ratio=sum(x[2] for x in ordered[len(ordered) // 4 :])
        / sum(x[3] for x in ordered[len(ordered) // 4 :]),
        by_case={x[1]: x[0] for x in ordered},
    )


def history(prompts):
    raw = read("results/v1-times.json")
    valid(set(raw) == {"10101", "10102", "10103"}, "Seeds")
    for run in raw.values():
        valid(set(run["decode_us"]) == set(prompts), "v1 population")
        for r in run["decode_us"].values():
            valid(
                all(len(r[k]) == 3 and all(map(positive, r[k])) for k in ("w12", "v1")), "v1 timing"
            )
    return concentration(
        {
            k: [median(median(r["decode_us"][k][m]) for r in raw.values()) for m in ("w12", "v1")]
            for k in prompts
        }
    )


def scale(prompts, ref):
    table = {}
    for size, bits, trials in [
        ("0.6B", 12, 3),
        ("0.6B", 4, 3),
        ("1.7B", 12, 3),
        ("4B", 12, 2),
        ("8B", 4, 1),
    ]:
        key = f"{size}-w{bits}"
        data = read("results/" + key + ".json")
        rows = data["rows"]
        valid(
            set(rows) == set(prompts) and data["bits"] == bits and data["checkpoint"] == size,
            "Scale profile",
        )
        valid(
            len(data["order"]) == trials
            and all(
                sorted(map(tuple, order)) == sorted((k, m) for k in prompts for m in FIXED)
                for order in data["order"]
            ),
            "Incomplete trial order",
        )
        for i, order in enumerate(data["order"]):
            plan = [(k, m) for k in prompts for m in FIXED]
            random.Random(2101 + i).shuffle(plan)
            valid(list(map(tuple, order)) == plan, "Unmatched fixed schedule")
        for row in rows.values():
            check_ids(row["ids"], 32)
            for m in FIXED:
                valid(len(row[m]) == trials, "Incomplete scale trial")
                for step in row[m]:
                    check_step(step, 32, m, False)

        def aggregate(name, m):
            return sum(median(v[name] for v in x[m]) for x in rows.values())

        methods = {
            m: dict(
                decode_tps=31e6 * len(rows) / aggregate("decode_us", m),
                request_tps=32e6 * len(rows) / aggregate("wall_us", m),
            )
            for m in FIXED
        }
        exact = (
            sum(v["ids"] == ref[k]["greedy"] for k, v in rows.items()) if size == "0.6B" else None
        )
        table[key] = dict(
            bits=bits,
            trials=trials,
            allocated=data["allocated"],
            methods=methods,
            cpu_matches=exact,
            revision=data["revision"],
        )
    return table


def peers(ref):
    table = {}
    for engine, file in [
        ("llama.cpp", "peers/llama.json"),
        ("ExLlamaV3", "peers/exllama/results.json"),
    ]:
        d = read(file)
        trials = d["trials"]
        sha = d["input_sha256"] if engine == "llama.cpp" else d["metadata"]["inputs_sha256"]
        valid(sha == digest(ROOT / "holdout/inputs.json") and len(trials) == 3, "Peer inputs")
        if engine == "llama.cpp":
            valid(any("offloaded 29/29" in v for v in d["offload"]), "GPU offload")
        for trial in trials:
            valid(set(trial) == set(ref), "Peer cases")
            for key, entry in trial.items():
                ids = entry["ids"]
                check_ids(ids, 32)
                valid(ids == trials[0][key]["ids"], "Trial divergence")
                if engine == "llama.cpp":
                    t = entry["server"]
                    valid(
                        (t["cache_n"], t["prompt_n"], t["predicted_n"]) == (0, 256, 32),
                        "Cache reuse",
                    )
                    wall = entry["request_ms"]
                    valid(wall >= t["predicted_ms"] > 0, "HTTP time")
                else:
                    valid(entry["total_ms"] >= entry["decode_ms"] > 0, "ExLlama time")
        wall_ms = sum(
            median(t[k].get("request_ms", t[k].get("total_ms")) for t in trials) for k in ref
        )
        exact = sum(t["ids"] == ref[k]["greedy"] for k, t in trials[0].items())
        table[engine] = dict(
            cpu_matches=exact, request_tps=32e3 * len(ref) / wall_ms, wall_ms=wall_ms
        )
        if engine == "llama.cpp":
            internal = sum(
                median(t[k]["server"]["prompt_ms"] + t[k]["server"]["predicted_ms"] for t in trials)
                for k in ref
            )
            table[engine]["internal_tps"] = 32e3 * len(ref) / internal
    return table


def bootstrap(rows):
    # Resample the programming and math template families, keeping their variants together.
    groups = collections.defaultdict(lambda: collections.defaultdict(list))
    for row in rows:
        category = row["category"]
        idx = int(row["id"].split("-")[1])
        if category == "Coding" and idx >= 60:
            category = "Open coding"
        groups[category][idx % 20 if category in ("Coding", "Math") else idx].append(row)
    blocks = []
    for category, units in groups.items():
        blocks.append(
            [tuple(sum(r[m]["decode_us"] for r in unit) for m in MODES) for unit in units.values()]
        )
    rng = random.Random(631)
    summary = []
    for _ in range(2000):
        sampled = [rng.choice(g) for g in blocks for _ in range(len(g))]
        a, b, c = map(sum, zip(*sampled))
        summary.append((a / c, b / c))
    return {
        name: [sorted(s)[i] for i in [49, 1949]]
        for name, s in zip(("vs_scalar", "vs_v1"), zip(*summary))
    }


def interactive(rows, queries):
    valid(len(rows) == len(queries) and {r["id"] for r in rows} == set(queries), "Request set")
    recorded = {r["id"]: r for r in rows}
    by_length = collections.defaultdict(list)
    for k in queries:
        prefix = recorded[k]["prefix"]
        check_ids(prefix, len(prefix))
        valid(4 <= len(prefix) <= 512, "Prompt shape")
        by_length[len(prefix)].append(k)
    lengths = sorted(by_length)
    rng = random.Random(2206)
    rng.shuffle(lengths)
    expected = [k for n in lengths for k in by_length[n]]
    valid(expected == [r["id"] for r in rows], "Request schedule")
    for r in rows:
        order = list(MODES)
        rng.shuffle(order)
        valid(order == r["order"], "Wrong order")
        q = queries[r["id"]]
        valid(
            r["category"] == q["category"]
            and set(r["order"]) == set(MODES)
            and len(r["order"]) == 3,
            "Method set",
        )
        ids = r["ids"]
        check_ids(ids, len(ids))
        valid(
            1 <= len(ids) <= 48
            and not EOS.intersection(ids[:-1])
            and (len(ids) == 48 or ids[-1] in EOS),
            "Stop rule",
        )
        for m in MODES:
            valid(r[m]["ids"] == ids, "Live token divergence")
            check_step(r[m], len(ids), m, True)
        exact = None if q["expected"] is None else r["text"] == q["expected"]
        valid(exact is r["correct"], "Answer key")
    categories = {}
    for category in ("All", "Coding", "Math", "Conversation"):
        qs = [r for r in rows if category == "All" or r["category"] == category]
        tokens = sum(len(r["ids"]) for r in qs)
        methods = {}
        for m in MODES:
            total = sum(r[m]["wall_us"] for r in qs)
            methods[m] = dict(
                tps=1e6 * (tokens - len(qs)) / sum(r[m]["decode_us"] for r in qs),
                request_tps=1e6 * tokens / total,
                total_s=total / 1e6,
                p50_ms=median(r[m]["wall_us"] for r in qs) / 1e3,
                p95_ms=sorted(r[m]["wall_us"] for r in qs)[math.ceil(len(qs) * 0.95) - 1] / 1e3,
            )
        categories[category] = dict(
            cases=len(qs),
            tokens=tokens,
            scored=sum(x["correct"] != None for x in qs),
            correct=sum(x["correct"] is True for x in qs),
            ended=sum(r["ids"][-1] in EOS for r in qs),
            methods=methods,
        )
    return dict(
        categories=categories,
        bootstrap=bootstrap(rows),
        widths=dict(
            sorted(
                collections.Counter(str(b) for r in rows for b, _, _ in r["live"]["trace"]).items()
            )
        ),
        concentration={
            m: concentration({r["id"]: (r["scalar"]["decode_us"], r[m]["decode_us"]) for r in rows})
            for m in ["live", "v1"]
        },
    )


def energy(windows):
    valid(
        len(windows) == 9
        and {(x["round"], x["method"]) for x in windows}
        == {(i, m) for i in range(3) for m in MODES},
        "Windows",
    )
    scheduled = [(i, m) for i in range(3) for m in MODES[i:] + MODES[:i]]
    valid([(w["round"], w["method"]) for w in windows] == scheduled, "Energy order")
    valid(
        all(b["start_mj"] >= a["end_mj"] for a, b in zip(windows, windows[1:])), "Counter ordering"
    )
    result = {}
    for method in MODES:
        group = [w for w in windows if w["method"] == method]
        valid(
            all(
                all(type(w[k]) is int for k in ("start_mj", "end_mj", "tokens"))
                and w["end_mj"] > w["start_mj"] > 0
                and w["tokens"] == 384
                and positive(w["seconds"])
                for w in group
            ),
            "Energy boundary",
        )
        values = [(w["end_mj"] - w["start_mj"]) / 1000 for w in group]
        result[method] = dict(
            jpt=median(values) / 384,
            power=median(v / w["seconds"] for v, w in zip(values, group)),
            minimum=min(values) / 384,
            maximum=max(values) / 384,
        )
    return result


def lookup():
    result = {}
    for s in SIZES:
        bits = 4 if s == "8B" else 12
        data = read(f"results/find-{s}-w{bits}.json")
        rows = data["rows"]
        valid(len(rows) == 16 and data["size"] == s and data["bits"] == bits, "Retrieval profile")
        for r, q in zip(rows, fixtures()):
            valid(all(r[k] == v for k, v in q.items()), "Retrieval inputs")
            valid(r["live"]["ids"] == r["scalar"]["ids"], "Retrieval divergence")
            ids = r["live"]["ids"]
            check_ids(ids, len(ids))
            valid(
                1 <= len(ids) <= 8
                and not EOS.intersection(ids[:-1])
                and (len(ids) == 8 or ids[-1] in EOS),
                "Retrieval stop",
            )
            for m in ["scalar", "live"]:
                check_step(r[m], len(ids), m, True, 8)
            valid(r["correct"] is (r["expected"] == r["output"]), "Retrieval grading")
            valid(
                r["restricted"] in list("ABCDEFGH")
                and r["restricted_ids"] == [ord(r["restricted"]) - 33],
                "Grammar mismatch",
            )
        result[s] = dict(
            exact=sum(r["correct"] for r in rows),
            short=sum(r["correct"] for r in rows[:8]),
            long=sum(r["correct"] for r in rows[8:]),
            restricted=sum(r["restricted"] == r["expected"] for r in rows),
        )
    return result


def integers(questions):
    d = read("results/integers.json")
    valid(d["digits"] == list(range(15, 25)) and d["max_chars"] == 5, "Integer alphabet")
    rows = d["rows"]
    valid(
        set(rows) == {k for k, q in questions.items() if q["expected"] is not None}, "Integer cases"
    )
    for r in rows.values():
        valid(
            0 < len(r["ids"]) <= 5
            and all(15 <= i <= 24 for i in r["ids"])
            and r["text"] == "".join(str(i - 15) for i in r["ids"]),
            "Integer grammar",
        )
    return {
        c: sum(
            r["text"] == questions[k]["expected"]
            for k, r in rows.items()
            if questions[k]["category"] == c
        )
        for c in ("Math", "Coding")
    }


def followups():
    queries = cases() + transfer()
    selected = {q["id"]: q for q in queries if q["expected"] is not None}
    fresh = instruction_cases()
    transfer_table = {}
    instruction_table = {}
    for size in SIZES[:3]:
        data = read(f"results/transfer-{size}.json")
        rows = data["rows"]
        valid(set(rows) == set(selected) and data["size"] == size, "Transfer population")
        for key, row in rows.items():
            raw, ids = row["raw"], row["ids"]
            check_ids(raw, len(ids) + 1)
            valid(
                1 <= len(ids) <= 5 and all(15 <= i <= 24 for i in ids) and raw[1:-1] == ids[1:],
                "Integer termination",
            )
            valid(len(ids) == 5 or raw[-1] not in range(15, 25), "Unexpected cutoff")
            valid("".join(str(i - 15) for i in ids) == row["text"], "Integer rendering")
            if key.startswith("T"):
                valid(re.fullmatch("[0-9]{1,5}", row["grammar"]), "Transfer grammar")

        def exact(method, new):
            return sum(
                rows[k][method] == q["expected"]
                for k, q in selected.items()
                if k.startswith("T") == new
            )

        transfer_table[size] = dict(
            original=exact("text", False), grammar=exact("grammar", True), stop=exact("text", True)
        )
        d = read(f"results/instruction-{size}.json")
        valid(
            len(d["demo"]) == 7
            and d["size"] == size
            and set(d["rows"]) == {q["id"] for q in fresh},
            "Instruction population",
        )
        for pair in d["rows"].values():
            valid(len(pair["examples"]["prefix"]) > len(pair["plain"]["prefix"]), "Demonstrations")
            for mode in ("plain", "examples"):
                seq = pair[mode]["ids"]
                check_ids(seq, len(seq))
                valid(
                    0 < len(seq) <= 16
                    and not EOS.intersection(seq[:-1])
                    and (seq[-1] in EOS or len(seq) == 16),
                    "Instruction stop",
                )
        instruction_table[size] = {
            m: sum(d["rows"][q["id"]][m]["text"] == q["expected"] for q in fresh)
            for m in ["plain", "examples"]
        }
    return dict(transfer=transfer_table, instruction=instruction_table)


def api_checks():
    data = read("results/http.json")
    valid(set(data) == set(SIZES[:3]), "Model set")
    for size, result in data.items():
        valid(result["model"] == "x288-qwen3-" + size.lower(), "API model")
        rows = result["calls"]
        valid(
            len(rows) == 4
            and rows[0] == rows[-1]
            and "Brussels" in rows[0]["text"]
            and rows[0]["reason"] == "stop"
            and rows[1]["reason"] == "length",
            "HTTP result",
        )
        for r in rows:
            u = r["usage"]
            valid(
                0 < u["completion_tokens"] <= r["limit"]
                and u["prompt_tokens"] + u["completion_tokens"] == u["total_tokens"],
                "HTTP usage",
            )
    return sum(len(x["calls"]) for x in data.values())


def build():
    prompts = read("holdout/inputs.json")
    reference = read("holdout/records.json")
    valid(len(prompts) == 12 and set(reference) == set(prompts), "Frozen inputs")
    for k, v in prompts.items():
        check_ids(v["prefix"], 256)
        valid(v["prefix"] == reference[k]["prefix"], "Reference prompt")
        check_ids(reference[k]["greedy"], 32)
    live = read("results/live.json")
    source = cases()
    valid(live["seed"] == 2206 and live["max_tokens"] == 48, "Schedule parameters")
    valid(
        live["cases_sha256"]
        == hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest(),
        "Prompt change",
    )
    queries = {q["id"]: q for q in source}
    return dict(
        device=live["device"],
        driver=live["driver"],
        history=history(prompts),
        scale=scale(prompts, reference),
        peers=peers(reference),
        retrieval=lookup(),
        live=interactive(live["rows"], queries),
        energy=energy(live["energy"]),
        integers=integers(queries),
        http=api_checks(),
        **followups(),
    )


def dashboard(data):
    names = ["W12 scalar", "W12 v1", "W12 adaptive"]
    categories = []
    for k, entry in data["live"]["categories"].items():
        note = (
            "Stop-aware decode, up to 48 IDs. All methods use the same end markers. Matches compare the entire "
            "sequence with scalar W12. "
        )
        if entry["scored"]:
            note += f"The model gave the exact required integer on {entry['correct']} of {entry['scored']} scored requests. "
        note += "Choose the energy study to see the independent GPU measurement."
        categories.append(
            dict(
                name=k + " · chat",
                note=note,
                methods=[
                    dict(
                        name=label,
                        tps=entry["methods"][m]["tps"],
                        cases=entry["cases"],
                        matches=entry["cases"],
                        joules=None,
                    )
                    for m, label in zip(MODES, names)
                ],
            )
        )
    base = data["scale"]["0.6B-w12"]
    comparison = [
        dict(
            name="X288 W12 v1",
            tps=base["methods"]["v1"]["request_tps"],
            matches=base["cpu_matches"],
            cases=12,
            joules=None,
        )
    ]
    for name, d in data["peers"].items():
        comparison.append(
            dict(
                name=name + (" Q8_0" if name == "llama.cpp" else " FP16"),
                tps=d["request_tps"],
                matches=d["cpu_matches"],
                cases=12,
                joules=None,
            )
        )
    categories.append(
        dict(
            name="Engine comparison",
            methods=comparison,
            note="Request throughput includes prompt processing. Matches use the independent 0.6B CPU output for 12 fixed prompts. llama.cpp includes local HTTP. Precision and runtime costs differ.",
        )
    )
    energy = data["energy"]
    categories.append(
        dict(
            name="GPU energy study",
            methods=[
                dict(name=label, tps=None, matches=None, cases=0, joules=energy[m]["jpt"])
                for m, label in zip(MODES, names)
            ],
            note="Separate sample of 12 fixed passages, 384 output tokens per window. Median of three GPU energy windows per method. No whole-system power measurement.",
        )
    )
    return dict(
        device=f"Measured on one {data['device']} with Qwen3-0.6B.",
        categories=categories,
        lookup=data["retrieval"],
    )


def manifest():
    entries = {}
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if (
            p.is_file()
            and rel.as_posix() != "SHA256SUMS"
            and not {".git", "__pycache__", ".pytest_cache", ".ruff_cache"}.intersection(rel.parts)
        ):
            entries[rel.as_posix()] = digest(p)
    return "".join(f"{entries[k]}  {k}\n" for k in sorted(entries))


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--manifest", action="store_true")
    args = a.parse_args()
    evidence = build()
    valid(evidence == read("results/summary.json"), "Published summary")
    html = (ROOT / "dashboard.html").read_text(encoding="utf-8")
    payload = re.search(r'<script type="application/json" id="evidence">(.+?)</script>', html)
    valid(payload and json.loads(payload[1]) == dashboard(evidence), "Dashboard payload")
    if args.manifest:
        valid(
            manifest() == (ROOT / "SHA256SUMS").read_text(encoding="utf-8"),
            "Archive inventory or checksum",
        )
    print(
        "Verified 4 model sizes, 240 stop-aware tasks, 64 retrieval trials, 140 integer probes and 2 peer engines."
    )
