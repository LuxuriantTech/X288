"""Grouped attention and direct cache appends for one independent stream."""

from contextlib import contextmanager
from copy import copy
from ctypes import byref, c_void_p
from hashlib import sha256
from pathlib import Path
from statistics import median
import math

HERE = Path(__file__).resolve().parent
GEOMETRIES = ((1024, 64), (2048, 128), (4096, 128), (8192, 128))
WIDTHS = (2, 4, 8)
PLANS = ("original", "group2", "group4")
REPEATS = 6
CAPACITY = 8464


def source():
    return (HERE.parent / "decode.cu").read_bytes() + b"\n" + (HERE / "decode25.cu").read_bytes()


@contextmanager
def module(gpu):
    from device import compile_cuda

    raw = source()
    ptx, info = compile_cuda(raw, gpu.info["capability"])
    handle = c_void_p()
    gpu.call("cuModuleLoadData", byref(handle), ptx)
    local = copy(gpu)
    local.kernels = dict(gpu.kernels)
    try:
        for symbol in ("append25", "group25_2", "group25_4"):
            fn = c_void_p()
            gpu.call("cuModuleGetFunction", byref(fn), handle, symbol.encode())
            local.kernels[symbol] = fn
        yield local
    finally:
        gpu.sync()
        gpu.call("cuModuleUnload", handle)


def attention(g, plan, width, args):
    splits = args[6]
    if plan == "original":
        return g.launch("check_prefix_6", 4 * splits, 128, *args, rows=width)
    h = int(plan[-1])
    return g.launch(f"group25_{h}", splits // h, 128, *args[:7], width, rows=8 * width)


def select(timings):
    """Use a grouped layout only past a 2% median time reduction."""
    values = {k: median(timings[k]) for k in PLANS}
    winner = min(values, key=values.get)
    return winner if values[winner] < 0.98 * values["original"] else "original"


def verify(report):
    if (
        report["source_sha256"] != sha256(source()).hexdigest()
        or report["capacity"] != CAPACITY
        or report["repeats"] != REPEATS
        or not report["device"]
    ):
        raise ValueError("Unrecognized attention calibration")
    schedule = [(n, s, b) for n, s in GEOMETRIES for b in WIDTHS]
    choices = {}
    for (n, s, b), case in zip(schedule, report["cases"], strict=True):
        if (case["n"], case["splits"], case["width"]) != (n, s, b):
            raise ValueError("Calibration coverage")
        timings = case["timings_us"]
        if set(timings) != set(PLANS) or any(
            len(row) != REPEATS
            or not all(type(x) in (float, int) and math.isfinite(x) and x > 0 for x in row)
            for row in timings.values()
        ):
            raise ValueError("Invalid attention timings")
        if (
            set(case["digests"]) != set(PLANS)
            or len(set(case["digests"].values())) != 1
            or case["base_cache"] != case["direct_cache"]
            or any(
                len(bytes.fromhex(d)) != 32 for d in (case["base_cache"], *case["digests"].values())
            )
        ):
            raise ValueError("Cache or attention bytes differ")
        chosen = select(timings)
        if case["selected"] != chosen:
            raise ValueError("Invalid launch selection")
        choices[f"{n}-{b}"] = chosen
    return choices


def calibrate(guard):
    """Compare exact bytes and CUDA event times without reading any model inputs."""
    import numpy as np
    from device import GPU

    rng = np.random.default_rng(250241)
    with GPU() as gpu, module(gpu) as g:
        raw = dict(
            source_sha256=sha256(source()).hexdigest(),
            device=g.info["device"],
            capacity=CAPACITY,
            repeats=REPEATS,
            cases=[],
            finite_keys=True,
        )
        q = g.upload(rng.standard_normal((8, 32, 128)).astype("e"))
        kv = [g.upload(rng.standard_normal((8, 8, 128)).astype("e")) for _ in range(2)]
        cache_size = 8 * CAPACITY * 392
        # Construct valid pitched tiles for all groups, even outside the queried range.
        tiles = rng.integers(0, 256, (8 * CAPACITY // 16, 16 * 392), dtype=np.uint8)
        packed = tiles[:, : 16 * 384].reshape(len(tiles), 16, 384)
        if not np.shares_memory(tiles, packed):
            raise ValueError("Cache writer needs a view")
        packed[:, :, :256] = rng.standard_normal((len(tiles), 16, 128)).astype("e").view("u1")
        tiles[:, 16 * 384 :] = rng.uniform(0.001, 0.02, (len(tiles), 64)).astype("e").view("u1")
        baseline = g.upload(tiles)
        direct = g.upload(tiles)
        pair = g.alloc(8 * 8 * 512)
        ctl = g.alloc(16 * 4)
        scores = g.alloc(8 * 32 * 128 * 512)
        meta = g.alloc(8 * 32 * 128 * 8)
        for n, s in GEOMETRIES:
            guard.sample()
            for b in WIDTHS:
                g.write(ctl, np.array([n] + [0] * 15, dtype=np.int32))
                g.launch("kv_pairs", b, 256, *kv, pair, b)()
                g.launch("store_wide", 2 * b, 128, pair, baseline, 8, CAPACITY, 0, b, 6, 1, ctl)()
                g.launch("append25", b, 256, *kv, direct, CAPACITY, ctl)()

                def digest(p, size):
                    return sha256(g.read(p, (size,), np.uint8).tobytes()).hexdigest()

                ref = digest(baseline, cache_size)
                trial = digest(direct, cache_size)
                if ref != trial:
                    raise ValueError("Fused append mismatch")
                args = q, direct, scores, meta, ctl, CAPACITY, s, c_void_p()
                plans = {k: attention(g, k, b, args) for k in PLANS}
                digests = {}
                for key, op in plans.items():
                    g.poison(scores, b * 32 * s * 512)
                    g.poison(meta, b * 32 * s * 8)
                    op()
                    digests[key] = sha256(
                        (digest(scores, b * 32 * s * 512) + digest(meta, b * 32 * s * 8)).encode()
                    ).hexdigest()
                if len(set(digests.values())) != 1:
                    raise ValueError(f"Grouped attention mismatch {n} {b}")
                timings = {key: [] for key in PLANS}
                for op in plans.values():
                    g.time_us([op], 6)
                import itertools

                for order in itertools.permutations(PLANS):
                    for key in order:
                        timings[key].append(g.time_us([plans[key]], 16))
                selected = select(timings)
                raw["cases"].append(
                    dict(
                        n=n,
                        splits=s,
                        width=b,
                        base_cache=ref,
                        direct_cache=trial,
                        digests=digests,
                        timings_us=timings,
                        selected=selected,
                    )
                )
                print(n, b, selected, [round(median(r), 2) for r in timings.values()], flush=True)
        verify(raw)
        return raw


def bind_bank(engine, local, choices, n, stack):
    """Keep decode graphs private to this length, including the 128-split plans."""
    from wide import DecodeBank
    from copy import copy

    class Bank(DecodeBank):
        def bind(self, route, width, build):
            if width == 1:
                return super().bind(route, width, build)

            def capture():
                original = engine.gpu
                current = copy(original)
                pending = None
                counts = [0, 0]

                def launch(name, blocks, threads, *args, **kw):
                    nonlocal pending
                    if pending is not None and name != "store_wide":
                        raise ValueError("Unexpected KV staging")
                    if name == "kv_pairs":
                        if args[3] != width or width not in WIDTHS:
                            raise ValueError("Unexpected append width")
                        pending = args
                        return noop
                    if name == "store_wide":
                        if (
                            pending is None
                            or args[0].value != pending[2].value
                            or args[2:8] != (8, engine.cap, 0, width, 6, 1)
                            or not args[-1]
                        ):
                            raise ValueError("Cache layout mismatch")
                        k, v, _, _ = pending
                        pending = None
                        counts[0] += 1
                        return local.launch(
                            "append25", width, 256, k, v, args[1], engine.cap, args[-1]
                        )
                    if name == "check_prefix_6":
                        if (
                            kw.get("rows") != width
                            or args[6] != route.splits
                            or args[5] != engine.cap
                            or threads != 128
                        ):
                            raise ValueError("Invalid attention shape")
                        counts[1] += 1
                        plan = choices.get(f"{n}-{width}", "original")
                        return attention(local, plan, width, args)
                    return original.launch(name, blocks, threads, *args, **kw)

                def noop():
                    pass

                current.launch = launch
                engine.gpu = current
                try:
                    seq = build()
                    if pending is not None or counts != [36, 36]:
                        raise ValueError("Incomplete graph")
                    return [op for op in seq if op is not noop]
                finally:
                    engine.gpu = original

            return super().bind(route, width, capture)

    return stack.enter_context(Bank(engine, variant="nova"))
