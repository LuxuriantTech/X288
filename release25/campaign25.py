"""Fresh, independent requests on one model. No prompt reuse across calls."""

from time import perf_counter
import protocol25 as spec
import prefill24
import prefill25
import decode25
import replay25
import campaign24


def measure(args, guard):
    from live import complete
    from cache23 import serving_route
    from wide import Program

    calibration = replay25.read(args.folder.parent / "calibrate" / "calibrate.json")
    choices = decode25.verify(calibration)
    controls = spec.inputs()
    archived = {group: replay25.historical(group)["scalar"] for group in spec.LENGTHS}
    shapes = sorted(set(n for lengths in spec.LENGTHS.values() for n in lengths))
    partial = args.folder / "inference.partial"
    with campaign24.resident(args.model_dir, shapes, spec.CAPACITY) as (
        engine,
        tok,
        meter,
        config,
        graphs,
        make,
        stack,
    ):
        if config["device"] != calibration["device"]:
            raise ValueError("Calibration device")
        guard.sample()
        stack.callback(prefill24.release, engine)
        t0 = perf_counter()
        with prefill24.install(engine, tail=True) as baseline:
            for n in shapes:
                graphs[n, "v24"] = make(n)
        engine.gpu.sync()
        t1 = perf_counter()
        print("v24 graphs", baseline, flush=True)
        local = stack.enter_context(decode25.module(engine.gpu))
        stack.callback(prefill25.release, engine)
        banks = {n: decode25.bind_bank(engine, local, choices, n, stack) for n in shapes}
        with prefill25.install(engine) as candidate:
            for n in shapes:
                graphs[n, "v25"] = stack.enter_context(
                    Program(engine, serving_route("8B", n, "nova"), n, (2, 4, 8), bank=banks[n])
                )
        engine.gpu.sync()
        t2 = perf_counter()
        print("v25 graphs", candidate, flush=True)
        raw = dict(
            **config,
            seed=spec.SEED,
            optimizer=dict(v24=baseline, v25=candidate),
            decode=calibration,
            setup_seconds=dict(v24=t1 - t0, v25=t2 - t1),
            scalar={},
            windows=[],
        )
        replay25.runtime(raw)

        def one(group, key, arm, budget=spec.LIMIT):
            guard.poll()
            ids = controls[group][key]
            mode = "scalar" if arm == "scalar" else "nova"
            return complete(graphs[len(ids), "base" if arm == "scalar" else arm], ids, budget, mode)

        for group, ns in spec.LENGTHS.items():
            for n in ns:
                key = next(k for k, ids in controls[group].items() if len(ids) == n)
                for arm in ("scalar", *spec.ARMS):
                    response = one(group, key, arm, 12)
                    if response["ids"] != archived[group][key]["ids"][:12]:
                        raise ValueError(f"{group} warmup mismatch on {arm} at {n} tokens")
        print("Warmup passed", flush=True)
        for group, group_inputs in controls.items():
            for k in sorted(group_inputs):
                res = one(group, k, "scalar")
                raw["scalar"][k] = res
                if res["ids"] != archived[group][k]["ids"]:
                    campaign24.save(partial, raw)
                    raise ValueError("Scalar drift " + k)
            campaign24.save(partial, raw)
            print("References", group, len(group_inputs), flush=True)
        for group, n, r, arm, order in spec.schedule():
            w = campaign24.observe(meter, guard, order, lambda key: one(group, key, arm))
            w.update(group=group, target=n, round=r, method=arm)
            raw["windows"].append(w)
            campaign24.save(partial, raw)
            for k, row in zip(order, w["responses"], strict=True):
                if row["ids"] != raw["scalar"][k]["ids"]:
                    raise ValueError(f"Different greedy path {k} round {r} {arm}")
            print(group, n, r, arm, round(w["wall_ns"] / 1e9, 3), "s", flush=True)
        partial.replace(args.folder / "inference.json")

        import serve25

        backend = serve25.Session(engine, tok, local, choices, guard)
        stack.callback(backend.close)
        api = serve25.smoke(backend, raw)
        campaign24.save(args.folder / "api.json", api)
        print("HTTP checks", serve25.verify(api, raw), flush=True)
