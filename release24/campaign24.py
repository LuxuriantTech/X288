"""Independent-input comparison for Qwen3-8B on a single resident W4 engine."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from pathlib import Path
import json
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "studies/context24"
sys.path[:0] = [str(HERE), str(HERE.parent), str(STUDY)]
import bench24
import source24
import prefill24

SLOTS = {"vector": "nova", "nova": "v24"}


def save(path, data):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(
        json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temp.replace(path)


@contextmanager
def resident(model_dir, lengths=bench24.LENGTHS, capacity=bench24.CAPACITY):
    from device import GPU
    from native import Libraries
    from model.profiles import load
    from engine import Engine
    from cache23 import prepare, serving_route
    from wide import DecodeBank, Program, draft_table
    from shape import SIZE
    from meter import Meter
    from draft23 import gpu_table
    from campaign23 import TABLE
    from campaign22 import TABLE as LEGACY

    if (
        SIZE != "8B"
        or sha256(gpu_table()).hexdigest() != TABLE
        or sha256(draft_table().tobytes()).hexdigest() != LEGACY
    ):
        raise ValueError("Invalid 8B environment or proposal tables")
    model = load(model_dir)
    print("Verified", model.revision, flush=True)
    with GPU() as gpu, Libraries(gpu) as lib, Meter() as meter, ExitStack() as stack:
        engine = Engine(lib, model, capacity, (4,), "k16v8", lanes=8)
        cached = prepare(engine, 4)
        runtime = dict(
            model=SIZE,
            bits=4,
            capacity=engine.cap,
            limit=bench24.LIMIT,
            device=gpu.info["device"],
            driver=meter.driver,
            revision=model.revision,
            engine_bytes=engine.allocated,
            weight_bytes=engine.weights[4].nbytes,
            cache_bytes=cached,
            cache_matrices=len(engine.prefill_weights),
            table_sha256=TABLE,
            prior_sha256=LEGACY,
            game_monitor=True,
        )
        banks = {
            arm: stack.enter_context(DecodeBank(engine, variant=arm)) for arm in ("base", "nova")
        }

        def make(n, arm="nova"):
            return stack.enter_context(
                Program(engine, serving_route(SIZE, n, arm), n, (2, 4, 8), bank=banks[arm])
            )

        graphs = {(n, arm): make(n, arm) for n in lengths for arm in banks}
        print("Baseline shapes", lengths, "cache", cached, flush=True)
        yield engine, model.tokenizer, meter, runtime, graphs, make, stack


def observe(meter, guard, order, one):
    guard.sample()
    low = meter.temperature()
    start = meter.mj()
    t0 = perf_counter_ns()
    rows = [one(k) for k in order]
    elapsed = perf_counter_ns() - t0
    end = meter.mj()
    high = meter.temperature()
    guard.sample()
    if not end > start:
        raise ValueError("Board counter did not advance")
    return dict(
        order=order,
        start_mj=start,
        end_mj=end,
        wall_ns=elapsed,
        temperatures_c=[low, high],
        game_start=False,
        game_end=False,
        game_running=False,
        responses=rows,
    )


def cohort(name, tokenizer, meter, runtime, graphs, folder, guard):
    from live import complete

    is_code = name == "source"
    source = source24.load_inputs() if is_code else bench24.load_inputs()
    if is_code:
        if source24.build(tokenizer) != source:
            raise ValueError("Source excerpts or tokenizer no longer match")
        seed = source24.SEED
        group_hash = sha256((STUDY / "results/source-inputs.json").read_bytes()).hexdigest()
        plan = source24.schedule()
    else:
        bench24.check_tokens(tokenizer, source)
        seed = bench24.SEED
        group_hash = bench24.INPUT_HASH
        plan = bench24.schedule(source["cases"])
    historical = json.loads((STUDY / "results" / (name + ".json")).read_bytes())
    raw = dict(**runtime, seed=seed, inputs_sha256=group_hash, **source, scalar={}, windows=[])
    prefixes = source["prefixes"]
    path = folder / (name + ".json")
    partial = path.with_suffix(".partial")

    def one(key, arm, limit=bench24.LIMIT):
        prefix = prefixes[key]
        return complete(
            graphs[len(prefix), "base" if arm == "scalar" else arm],
            prefix,
            limit,
            "scalar" if arm == "scalar" else "nova",
        )

    for n in sorted(set(map(len, prefixes.values()))):
        key = next(k for k, v in prefixes.items() if len(v) == n)
        for arm in ("scalar", "nova", "v24"):
            trial = one(key, arm, 12)
            if trial["ids"] != historical["scalar"][key]["ids"][:12]:
                raise ValueError(f"{name} warmup mismatch on {arm} at {n} tokens")
    print(name, "warmup passed", flush=True)
    for i, k in enumerate(sorted(prefixes)):
        row = one(k, "scalar")
        raw["scalar"][k] = row
        if row["ids"] != historical["scalar"][k]["ids"]:
            save(partial, raw)
            raise ValueError("Scalar drift on " + k)
        if (i + 1) % 16 == 0:
            print(name, "scalar", i + 1, flush=True)
    save(partial, raw)
    for n, r, slot, order in plan:
        arm = SLOTS[slot]
        window = observe(meter, guard, order, lambda k: one(k, arm))
        window.update(target=n, round=r, method=arm)
        raw["windows"].append(window)
        save(partial, raw)
        for k, row in zip(order, window["responses"], strict=True):
            if row["ids"] != raw["scalar"][k]["ids"]:
                raise ValueError(f"{arm} token mismatch on {k} round {r}")
        print(name, r, n, arm, round(window["wall_ns"] / 1e9, 3), "s", flush=True)
    partial.replace(path)


def run(args, guard):
    with resident(args.model_dir) as (engine, tok, meter, config, graphs, make, stack):
        stack.callback(prefill24.release, engine)
        with prefill24.install(engine, tail=not args.no_tail) as info:
            for n in bench24.LENGTHS:
                graphs[n, "v24"] = make(n)
        config["optimizer"] = info
        print("Candidate graphs", info, flush=True)
        for name in ("inference", "source"):
            cohort(name, tok, meter, config, graphs, args.folder, guard)
        import serve24

        main = json.loads((args.folder / "inference.json").read_bytes())
        api = serve24.smoke(engine, tok, graphs[128, "nova"].bank, main, guard)
        save(args.folder / "api.json", api)
        print("HTTP", serve24.verify(api, main), "passed", flush=True)
        if args.with_prefix:
            import prefix24

            prefix24.collect(args, guard, engine, tok, meter, config, graphs, make)
