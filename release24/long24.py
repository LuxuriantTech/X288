"""Independent, multi-file code reviews up to 8,192 formatted tokens."""

from hashlib import sha256
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "studies/context24")]
import analysis24 as a
from analysis24 import require
import campaign24
import prefill24
import replay24

LENGTHS = (4096, 8192)
CAPACITY = 8464
SEED = 240821
HEADINGS = ("Review question", "Question", "Code review question")
# Each task reads a contiguous prefix of the named, concatenated release files.
CASES = {
    "attention": (
        ("engine.py", "decode.cu", "resident.cu"),
        "How are attention inputs prepared and reused? Identify one shape invariant to test.",
    ),
    "execution": (
        ("wide.py", "device.py", "native.py", "engine.py"),
        "Which operations must keep their buffers alive across launches? Give one example and its failure mode.",
    ),
    "serving": (
        ("serve.py", "backend.py", "test_serve.py", "engine.py"),
        "Trace one request through validation and execution. Which boundary case deserves another test?",
    ),
    "quality": (
        ("audit.py", "test_evidence.py", "audit21.py"),
        "Which consistency checks prevent a misleading result? Explain one case with file or function names.",
    ),
    "workloads": (
        ("holdout23.py", "holdout22.py", "challenges.py"),
        "Explain how the evaluation examples differ. Suggest a test that would catch accidental duplication.",
    ),
    "policy": (
        ("width22.py", "test_width22.py", "audit23.py", "campaign23.py", "draft23.py"),
        "Which decisions affect the verification width? Give an example of a boundary input to test.",
    ),
}
INPUTS = HERE / "long-inputs.json"
DIGEST = "a88928696c71f1c11fc2d30dcd432f13005a90c7c5da046937a6314574907e19"


def bundle(family):
    files, question = CASES[family]
    code = "".join(
        "\n\nFile " + name + "\n" + (ROOT / name).read_text(encoding="utf-8") for name in files
    )
    # Quote literal chat delimiters in server source so they remain ordinary text.
    code = code.replace("<|", "< |").replace("|>", "| >")
    return (
        "Review this source bundle. The final file may end mid-line.",
        code,
        "\n\nReview question\n" + question,
    )


def build(tokenizer):
    from generate import chat_ids

    result = {}
    for family in CASES:
        head, text, tail = bundle(family)
        pieces = tokenizer.encode(text, add_special_tokens=False).ids
        for n in LENGTHS:
            target = n - len(chat_ids(tokenizer, head + tail))
            first = len(tokenizer.decode(pieces[: target - 6], skip_special_tokens=False))
            for heading in HEADINGS:
                for k in range(max(1, first - 8), min(len(text) + 1, first + 96)):
                    part = text[:k]
                    ids = chat_ids(
                        tokenizer, head + part + tail.replace("Review question", heading)
                    )
                    if len(ids) == n:
                        result[f"{family}-{n}"] = dict(chars=len(part), heading=heading, ids=ids)
                        break
                else:
                    continue
                break
            else:
                raise ValueError(f"Cannot build exact length {family} {n}, available {len(pieces)}")
    return result


def frozen():
    table = replay24.read(INPUTS, DIGEST)
    require(set(table) == {f"{k}-{n}" for k in CASES for n in LENGTHS}, "Long prompt keys")
    for family in CASES:
        _, text, _ = bundle(family)
        last = 0
        for n in LENGTHS:
            item = table[f"{family}-{n}"]
            require(
                item["heading"] in HEADINGS
                and last < item["chars"] <= len(text)
                and len(item["ids"]) == n
                and item["ids"][0] == 151644
                and all(type(i) is int and 0 <= i < 151936 for i in item["ids"]),
                "Long prompt coverage",
            )
            last = item["chars"]
    return table


def windows():
    for r in range(2):
        rng = random.Random(SEED + r)
        for n in LENGTHS[:: 1 if r == 0 else -1]:
            order = [f"{k}-{n}" for k in CASES]
            rng.shuffle(order)
            arms = replay24.ARMS if (r + LENGTHS.index(n)) % 2 == 0 else replay24.ARMS[::-1]
            for arm in arms:
                yield n, r, arm, order


def run(args, guard):
    from live import complete

    table = frozen()
    with campaign24.resident(args.model_dir, LENGTHS, CAPACITY) as (
        engine,
        tok,
        meter,
        config,
        graphs,
        make,
        stack,
    ):
        if build(tok) != table:
            raise ValueError("Long tokenization mismatch")
        stack.callback(prefill24.release, engine)
        with prefill24.install(engine, tail=not args.no_tail) as info:
            for n in LENGTHS:
                graphs[n, "v24"] = make(n)
        print("Long graphs", info, flush=True)
        raw = dict(**config, optimizer=info, seed=SEED, inputs_sha256=DIGEST, scalar={}, windows=[])
        partial = args.folder / "long.partial"

        def one(key, arm, budget=config["limit"]):
            ids = table[key]["ids"]
            base = arm == "scalar"
            return complete(
                graphs[len(ids), "base" if base else arm], ids, budget, "scalar" if base else "nova"
            )

        for n in LENGTHS:
            key = f"{next(iter(CASES))}-{n}"
            control = one(key, "scalar", 12)["ids"]
            for arm in replay24.ARMS:
                require(one(key, arm, 12)["ids"] == control, "Long warmup mismatch")
        for key in table:
            raw["scalar"][key] = one(key, "scalar")
        campaign24.save(partial, raw)
        print("Long scalar references", len(table), flush=True)
        for n, r, arm, order in windows():
            w = campaign24.observe(meter, guard, order, lambda key: one(key, arm))
            w.update(target=n, round=r, method=arm)
            raw["windows"].append(w)
            campaign24.save(partial, raw)
            for key, row in zip(order, w["responses"], strict=True):
                require(row["ids"] == raw["scalar"][key]["ids"], f"Long mismatch {key} {arm}")
            print(n, r, arm, round(w["wall_ns"] / 1e9, 3), "s", flush=True)
        partial.replace(args.folder / "long.json")


def verify(raw, primary):
    """Match the independent-arm schedule before paired resampling."""
    table = frozen()
    require(
        raw["seed"] == SEED and raw["capacity"] == CAPACITY and raw["inputs_sha256"] == DIGEST,
        "Long configuration",
    )
    for field in (
        "model",
        "revision",
        "weight_bytes",
        "bits",
        "limit",
        "device",
        "driver",
        "table_sha256",
        "prior_sha256",
        "game_monitor",
    ):
        require(
            raw[field] == primary[field] and type(raw[field]) is type(primary[field]),
            "Long runtime " + field,
        )
    require(
        raw["engine_bytes"] > primary["engine_bytes"]
        and 0 <= raw["cache_bytes"] <= 1 << 30
        and 0 <= raw["cache_matrices"] <= 144,
        "Long memory",
    )
    meta = raw["optimizer"]
    require(
        meta["source_sha256"] == sha256(prefill24.source()).hexdigest()
        and meta["tail_enabled"] == primary["optimizer"]["tail_enabled"]
        and meta["fused_stores"] == 36 * len(LENGTHS)
        and meta["restore_calls"] == (144 - raw["cache_matrices"]) * len(LENGTHS)
        and meta["extra_weight_bytes"] == 0
        and meta["tail_rows"] == 128
        and meta["tail_plans"] == len(LENGTHS) * int(meta["tail_enabled"]),
        "Long graph identity",
    )
    require(set(raw["scalar"]) == set(table), "Long scalar inputs")
    prefixes = {k: item["ids"] for k, item in table.items()}
    for key, row in raw["scalar"].items():
        a.replay(prefixes[key], row, "scalar")
    plan = []
    replay = []
    for w, (n, r, arm, order) in zip(raw["windows"], windows(), strict=True):
        require(
            w["method"] == arm and w["game_running"] is False, "Long window order or active game"
        )
        plan.append((n, r, "nova", order))
        replay.append(dict(w, method="nova"))
    families = sorted(CASES)
    common = a.validate_windows(dict(raw, prefixes=prefixes, windows=replay), families, plan)
    counters = {(arm, k): common["nova", k] for arm in replay24.ARMS for k in prefixes}
    rng = random.Random(SEED)
    draws = [[rng.randrange(len(families)) for _ in families] for i in range(replay24.RESAMPLES)]
    result = {}
    for n in LENGTHS:
        selected = [w for w in raw["windows"] if w["target"] == n]
        methods, delta = replay24.compare(selected, counters)
        jobs = [dict(family=f, tokens=len(raw["scalar"][f"{f}-{n}"]["ids"])) for f in families]
        paired, _ = replay24.paired(selected, jobs, {f"{f}-{n}": f for f in families}, draws)
        delta.update(paired)
        rounds = [
            dict(
                round=i,
                delta=replay24.compare([w for w in selected if w["round"] == i], counters)[1],
            )
            for i in range(2)
        ]
        result[str(n)] = dict(
            methods=methods, delta=delta, rounds=rounds, tasks=jobs, cases=len(families)
        )
    rows = [row for w in raw["windows"] for row in w["responses"]]
    return dict(
        capacity=CAPACITY,
        cache_bytes=raw["cache_bytes"],
        engine_bytes=raw["engine_bytes"],
        scalar_requests=len(table),
        requests=len(rows),
        matched_ids=sum(len(r["ids"]) for r in rows),
        lengths=result,
        windows=len(replay),
        families=len(families),
        resamples=replay24.RESAMPLES,
    )
