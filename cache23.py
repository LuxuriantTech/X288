"""One bounded cache of immutable prefill matrices. Decode uses packed weights."""

from ctypes import byref, c_size_t
from dataclasses import replace

BUDGET = 1 << 30
RESERVE = 2 << 30
MODELS = ("0.6B", "1.7B", "4B", "8B")


def profile(size):
    if size not in MODELS:
        raise ValueError("Invalid size")
    return 4 if size == "8B" else 12


def serving_route(size, n, method):
    from study import make_route

    r = make_route("w4kv6" if profile(size) == 4 else "w12kv8", n)
    return replace(
        r,
        name="w4kv8" if r.packed == 4 else r.name,
        kv="k16v8",
        splits=4 if n < r.splits else r.splits,
        cached=method == "nova",
    )


def plan(layers, free, budget=BUDGET):
    """Choose whole matrices in execution order and keep a device headroom reserve."""
    if type(budget) is not int or not 0 <= budget <= BUDGET:
        raise ValueError("Invalid prefill budget")
    left = min(budget, max(0, free - RESERVE))
    for layer in layers:
        for name in ("qkv", "attn", "pair", "down"):
            wt = layer[name]
            size = 2 * wt.rows * wt.cols
            if size <= left:
                left -= size
                yield wt, size


def prepare(engine, packed, budget=BUDGET):
    """Prepare once before graph capture. Standard restoration covers the remainder."""
    if engine.prefill_weights or engine.owner is not None or packed not in (4, 12):
        raise ValueError("Invalid state for prefill cache")
    gpu = engine.gpu
    free, total = c_size_t(), c_size_t()
    gpu.call("cuMemGetInfo_v2", byref(free), byref(total))
    from engine import ceil

    count = 0
    for wt, size in plan(engine.weights[packed].layers, free.value, budget):
        dest = gpu.alloc(size)
        gpu.launch(f"restore{packed}", ceil(size // 2, 1024), 256, wt.w, wt.s, dest, size // 2)()
        engine.prefill_weights[wt.w.value] = dest
        count += size
    gpu.sync()
    return count
