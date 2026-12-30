"""Follow-up on the 8B service at its full 256-token generation limit."""

from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter_ns
from pathlib import Path
import argparse
import random

import campaign23
from cache23 import serving_route
import probe21

LIMIT = 256
SEED = 230256


def questions():
    return [q for q in campaign23.study("8B")[0] if int(q["id"].split("-")[-1]) <= 4]


def schedule():
    for index, order in enumerate((("vector", "nova"), ("nova", "vector"))):
        keys = [q["id"] for q in questions()]
        random.Random(SEED + index).shuffle(keys)
        for method in order:
            yield index, method, keys


def loopback(backend):
    from serve import LocalServer

    # Keep CUDA on the owner thread. The client never accesses the backend directly.
    with LocalServer(backend, 0) as server, ThreadPoolExecutor(max_workers=1) as pool:

        def client():
            try:
                return probe21.run(server.server_port)
            finally:
                server.shutdown()

        request = pool.submit(client)
        server.serve_forever(poll_interval=0.1)
        return request.result()


def collect(backend, out):
    from generate import chat_ids
    from live import complete
    from meter import Meter
    from scale import write
    from wide import DecodeBank, Program

    e = backend.engine
    prefixes = {q["id"]: chat_ids(backend.tok, q["prompt"]) for q in questions()}
    with Meter() as meter, ExitStack() as stack:
        banks = {"nova": backend.bank}
        for v in ("base", "vector"):
            banks[v] = stack.enter_context(DecodeBank(e, variant=v))
        programs = {}
        for n in sorted(set(map(len, prefixes.values()))):
            for name, bank in banks.items():
                programs[n, name] = stack.enter_context(
                    Program(e, serving_route("8B", n, name), n, (2, 4, 8), bank=bank)
                )

        def one(key, method, limit=LIMIT):
            prefix = prefixes[key]
            name = "base" if method == "scalar" else method
            return complete(programs[len(prefix), name], prefix, limit, method)

        print("Checking scalar outputs", flush=True)
        reference = {k: one(k, "scalar") for k in prefixes}
        for k in prefixes:
            for name in ("vector", "nova"):
                one(k, name, 10)
        data = dict(
            model="8B",
            bits=4,
            capacity=e.cap,
            device=e.gpu.info["device"],
            driver=meter.driver,
            seed=SEED,
            limit=LIMIT,
            prefixes=prefixes,
            scalar=reference,
            revision=backend.revision,
            table_sha256=campaign23.TABLE,
            set_sha256=campaign23.FROZEN,
            cache_bytes=sum(e.gpu.sizes[p.value] for p in e.prefill_weights.values()),
            windows=[],
        )
        for i, name, order in schedule():
            temp = meter.temperature()
            before = meter.mj()
            now = perf_counter_ns()
            responses = [one(key, name) for key in order]
            elapsed = perf_counter_ns() - now
            after = meter.mj()
            end = meter.temperature()
            if after <= before or any(
                row["ids"] != reference[k]["ids"] for k, row in zip(order, responses)
            ):
                raise ArithmeticError("Energy or sequence mismatch")
            data["windows"].append(
                dict(
                    round=i,
                    method=name,
                    order=order,
                    start_mj=before,
                    end_mj=after,
                    temperatures_c=[temp, end],
                    wall_ns=elapsed,
                    responses=responses,
                )
            )
            write(out.with_suffix(".partial"), data)
            print(i, name, round(elapsed / 1e9, 2), "seconds", after - before, "mJ", flush=True)
        write(out, data)
        out.with_suffix(".partial").unlink(missing_ok=True)


def validate(data, short):
    from audit import valid, EOS
    from audit22 import summarize_windows, timing, delta
    import trace23

    keys = {q["id"] for q in questions()}
    valid(
        data["capacity"] == 2320
        and data["seed"] == SEED
        and data["limit"] == LIMIT
        and data["model"] == "8B"
        and set(data["prefixes"]) == keys == set(data["scalar"]),
        "Long test",
    )
    valid(
        all(
            data[k] == short[k]
            for k in ("bits", "revision", "model", "device", "driver", "table_sha256", "set_sha256")
        ),
        "Changed model or environment",
    )
    valid(0 <= data["cache_bytes"] <= 1 << 30, "Cache size")
    controls = {}
    same = 0
    for k in keys:
        trial = data["scalar"][k]
        timing(trial)
        prefix = data["prefixes"][k]
        valid(prefix == short["prefixes"][k], "Prompt mismatch")
        trace23.verify(prefix, trial["ids"], trial["trace"], "scalar", LIMIT)
        controls[k] = trial["ids"]
        same += trial["ids"][: campaign23.LIMIT] == short["scalar"][k]["ids"]
    # Preserve a deterministic order for paired bootstrap sampling.
    controls = {q["id"]: controls[q["id"]] for q in questions()}
    score, _ = summarize_windows(
        data["windows"],
        list(schedule()),
        data["prefixes"],
        controls,
        LIMIT,
        replay=trace23.verify,
        pairs=[("vector", "nova")],
    )
    score.update(
        eos=sum(ids[-1] in EOS for ids in controls.values()),
        matching_first_48=same,
        early=sum(short["scalar"][k]["ids"][-1] in EOS for k in keys),
        cache_bytes=data["cache_bytes"],
    )
    score["comparisons"]["nova_vs_vector"]["wall_pct"] = delta(
        score["methods"]["vector"]["wall_tps"], score["methods"]["nova"]["wall_tps"]
    )
    return score


if __name__ == "__main__":
    from backend import Backend
    from scale import write
    from shape import SIZE

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--api-out", type=Path, required=True)
    args = parser.parse_args()
    if SIZE != "8B":
        parser.error("Set X288_SIZE to 8B.")
    print("Loading 8B service", flush=True)
    with Backend(args.model_dir, "nova") as backend:
        print("Testing HTTP", flush=True)
        http = loopback(backend)
        write(args.api_out, http)
        print("Loopback closed", flush=True)
        collect(backend, args.out)
        print(probe21.check(http, "8B"), "HTTP checks passed")
