"""Independent Qwen3-8B prefill extension. Keep every v2.4 graph valid."""

from contextlib import contextmanager
from copy import copy
from ctypes import byref, c_size_t, c_void_p
from hashlib import sha256
from pathlib import Path

BUDGET = 2 << 30
RESERVE = 2 << 30


def source():
    here = Path(__file__).resolve().parent
    return (here.parent / "decode.cu").read_bytes() + b"\n" + (here / "prefill25.cu").read_bytes()


def plan(layers, existing, free, budget=BUDGET):
    """Admit whole additional matrices after the original cache is resident."""
    if type(budget) is not int or not 0 <= budget <= BUDGET:
        raise ValueError("Invalid additional weight budget")
    left = min(budget, max(0, free - RESERVE))
    used = set(existing)
    for layer in layers:
        for name in ("qkv", "attn", "pair", "down"):
            wt = layer[name]
            size = 2 * wt.rows * wt.cols
            if wt.w.value not in used and size <= left:
                if wt.q != 4 or size % 64:
                    raise ValueError("Invalid W4 matrix")
                used.add(wt.w.value)
                left -= size
                yield wt, size


class _Private:
    def __init__(self, engine, fast, budget):
        self.base = engine.prefill_weights
        self.extra = {}
        self.module = c_void_p()
        self.fast = fast
        self.budget = budget
        gpu = engine.gpu
        self.local = copy(gpu)
        self.local.kernels = dict(gpu.kernels)
        digest = None
        try:
            if fast:
                from device import compile_cuda

                code = source()
                digest = sha256(code).hexdigest()
                ptx, _ = compile_cuda(code, gpu.info["capability"])
                gpu.call("cuModuleLoadData", byref(self.module), ptx)
                for symbol in ("head_rope25", "activate25"):
                    fn = c_void_p()
                    gpu.call("cuModuleGetFunction", byref(fn), self.module, symbol.encode())
                    self.local.kernels[symbol] = fn

            free, total = c_size_t(), c_size_t()
            gpu.call("cuMemGetInfo_v2", byref(free), byref(total))
            size = 0
            for wt, length in plan(engine.weights[4].layers, self.base, free.value, budget):
                ptr = gpu.alloc(length)
                self.extra[wt.w.value] = ptr
                count = length // 2
                gpu.launch("restore4", (count + 1023) // 1024, 256, wt.w, wt.s, ptr, count)()
                size += length
            gpu.sync()
            self.info = dict(
                fast=fast,
                fast_source_sha256=digest,
                free_before_bytes=free.value,
                reserve_bytes=RESERVE,
                budget_bytes=budget,
                base_matrices=len(self.base),
                extra_weight_bytes=size,
                extra_matrices=len(self.extra),
            )
        except BaseException:
            self.close(gpu)
            raise

    def close(self, gpu):
        gpu.sync()
        for key, ptr in list(self.extra.items()):
            gpu.call("cuMemFree_v2", ptr)
            gpu.allocations.remove(ptr)
            del gpu.sizes[ptr.value]
            del self.extra[key]
        if self.module:
            gpu.call("cuModuleUnload", self.module)
            self.module = c_void_p()

    def view(self, gpu, info):
        """Install below the v2.4 builder so trimmed grids are already resolved."""
        if not self.fast:
            return gpu

        def launch(name, blocks, threads, *args, **kwargs):
            if name == "head_norm_rope" and args[8] == 0:
                if threads != 128 or blocks % 40 or args[9] != 0:
                    raise ValueError("Unexpected prefill head geometry")
                info["head_calls"] += 1
                return self.local.launch("head_rope25", blocks // 8, 256, *args[:7])
            if name == "activate" and args[2] >= 128:
                if threads != 256 or blocks != 48 * args[2]:
                    raise ValueError("Unexpected prefill activation geometry")
                info["activation_calls"] += 1
                return self.local.launch("activate25", blocks // 4, 256, *args[:2])
            return gpu.launch(name, blocks, threads, *args, **kwargs)

        device = copy(gpu)
        device.launch = launch
        return device


@contextmanager
def install(engine, *, fast=True, budget=BUDGET):
    """Construct v2.5 programs. Keep the v2.4 module alive for both sets of graphs."""
    try:
        import prefill24
    except ModuleNotFoundError:
        from release24 import prefill24

    if type(fast) is not bool or type(budget) is not int or not 0 <= budget <= BUDGET:
        raise ValueError("Invalid prefill options")
    if getattr(engine, "_prefill25_active", False):
        raise ValueError("Nested candidate installation")
    # Ensure the baseline module is initialized on the original GPU facade.
    with prefill24.install(engine, tail=True):
        pass
    gpu, base = engine.gpu, engine.prefill_weights
    if not hasattr(engine, "_prefill25"):
        engine._prefill25 = _Private(engine, fast, budget)
    state = engine._prefill25
    if state.base is not base or state.fast != fast or state.budget != budget:
        raise ValueError("Release existing candidate graphs before changing prefill options")
    engine._prefill25_active = True
    stats = dict(head_calls=0, activation_calls=0)
    try:
        engine.prefill_weights = {**base, **state.extra}
        engine.gpu = state.view(gpu, stats)
        with prefill24.install(engine, tail=True) as info:
            info.update(state.info)
            info.update(stats)
            try:
                yield info
            finally:
                info.update(stats)
    finally:
        engine.gpu = gpu
        engine.prefill_weights = base
        del engine._prefill25_active


def release(engine):
    """Call after closing all v2.5 graphs, before the final prefill24.release."""
    if getattr(engine, "_prefill25_active", False):
        raise ValueError("Cannot release during capture")
    if hasattr(engine, "_prefill25"):
        engine._prefill25.close(engine.gpu)
        del engine._prefill25
