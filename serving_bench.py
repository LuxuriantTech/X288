"""Follow-up checks for short power windows and repeated prompt lengths."""

import argparse
from pathlib import Path
from time import perf_counter_ns

from challenges import cases

ARMS = ("original", "shared", "expanded")
CAPS = (2, 2, 8)
ENERGY = ("v1", "live", "bank")
LOOPS = 8
BUDGET = 48


def run(root, out):
    from backend import Backend, SHAPE_LIMIT
    from live import complete
    from meter import Meter
    from scale import write
    from shape import SIZE
    from study import make_route
    from wide import Program, DecodeBank
    from audit import read

    if SIZE != "0.6B" or SHAPE_LIMIT != CAPS[-1]:
        raise ValueError("Unexpected profile")
    inputs = read("holdout/inputs.json")
    queries = cases()
    raw = dict(model=SIZE, energy=[], streams=[])
    with Backend(root, "adaptive") as backend, Meter() as meter:
        e = backend.engine
        raw.update(device=e.gpu.info["device"], driver=meter.driver)

        # Each stream starts with an empty shape cache and an empty decode bank.
        # All arms run the same backend code. Only width policy, bank and LRU bound vary.
        def visit(arm):
            backend.shape_limit = CAPS[ARMS.index(arm)]
            backend.method = "v1" if arm == "original" else "adaptive"
            rows = []
            for q in queries:
                messages = [dict(role="user", content=q["prompt"])]
                before = set(backend.graphs)
                start = perf_counter_ns()
                response = backend.complete(messages, BUDGET)
                stop = perf_counter_ns()
                rows.append(
                    dict(
                        id=q["id"],
                        hit=response["prompt_tokens"] in before,
                        wall_us=(stop - start) / 1e3,
                        **response,
                    )
                )
            for program in backend.graphs.values():
                program.close()
            backend.graphs.clear()
            e.prefills.clear()
            return dict(arm=arm, requests=rows)

        original_bank = backend.bank
        try:
            # One request outside the stream pays for context startup.
            backend.complete([dict(role="user", content="What does a stopwatch measure?")], 8)
            for program in backend.graphs.values():
                program.close()
            backend.graphs.clear()
            e.prefills.clear()
            for i in range(3):
                for arm in ARMS[i:] + ARMS[:i]:
                    with DecodeBank(e) as bank:
                        backend.bank = None if arm == "original" else bank
                        row = visit(arm)
                        raw["streams"].append(row)
                        print(
                            "stream",
                            i,
                            arm,
                            sum(x["hit"] for x in row["requests"]),
                            round(sum(x["wall_us"] for x in row["requests"]) / 1e6, 3),
                            flush=True,
                        )
                        write(out, raw)
        finally:
            backend.shape_limit = CAPS[-1]
            backend.bank = original_bank
        # The same 12 passages with longer windows, using the serving arena.
        route = make_route("w12kv8", 256)
        with (
            Program(e, route, 256, (2, 4, 8)) as unshared,
            Program(e, route, 256, (2, 4, 8), bank=backend.bank) as shared,
        ):

            def window(arm, loops):
                fast = arm == "bank"
                return [
                    complete(
                        shared if fast else unshared, q["prefix"], 32, "adaptive" if fast else arm
                    )["ids"]
                    for _ in range(loops)
                    for q in inputs.values()
                ]

            expected = window("v1", 1)
            for arm in ENERGY:
                if window(arm, 1) != expected:
                    raise ArithmeticError("Warmup mismatch")
            for i in range(3):
                for arm in ENERGY[i:] + ENERGY[:i]:
                    before = meter.mj()
                    start = perf_counter_ns()
                    ids = window(arm, LOOPS)
                    secs = (perf_counter_ns() - start) / 1e9
                    after = meter.mj()
                    if ids != expected * LOOPS or after <= before:
                        raise ArithmeticError("Power window mismatch")
                    raw["energy"].append(
                        dict(
                            method=arm,
                            round=i,
                            tokens=sum(map(len, ids)),
                            ids=ids,
                            start_mj=before,
                            end_mj=after,
                            seconds=secs,
                        )
                    )
                    print("energy", i, arm, round(secs, 3), flush=True)
        write(out, raw)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.model_dir, a.out)
