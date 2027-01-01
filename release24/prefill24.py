"""Opt-in Qwen3-8B prefill graph construction for the v2.3 resident engine."""

from contextlib import contextmanager
from copy import copy
from ctypes import byref, c_void_p
from hashlib import sha256
from pathlib import Path


def source():
    here = Path(__file__).resolve().parent
    return (here.parent / "decode.cu").read_bytes() + b"\n" + (here / "prefill24.cu").read_bytes()


def _load(gpu):
    from device import compile_cuda

    code = source()
    ptx, details = compile_cuda(code, gpu.info["capability"])
    module = c_void_p()
    gpu.call("cuModuleLoadData", byref(module), ptx)
    try:
        # Keep new symbols out of the resident GPU's function dictionary.
        local = copy(gpu)
        local.kernels = dict(gpu.kernels)
        for name in ("restore4_24", "planar_k16v8_24"):
            fn = c_void_p()
            gpu.call("cuModuleGetFunction", byref(fn), module, name.encode())
            local.kernels[name] = fn
        return module, local, dict(details, source_sha256=sha256(code).hexdigest())
    except BaseException:
        gpu.call("cuModuleUnload", module)
        raise


def _noop():
    """The following fused store consumes the original planes directly."""


class _Tail:
    """Keep 128 final positions in compact scratch after the final full SDPA."""

    rows = 128

    def __init__(self, engine, n):
        from shape import D, FF, Q

        self.engine = engine
        self.original = engine.linear
        self.layer = engine.weights[4].layers[-1]
        self.n, self.ff = n, FF
        self.ctx = c_void_p(engine.ctx.value + (n - self.rows) * Q * 2)
        self.res = c_void_p(engine.res.value + (n - self.rows) * D * 4)
        self.stage = 0

    def linear(self, ops, wt, x, y, n, vec, threads, logits=False, *, cached=False):
        for index, key in enumerate(("attn", "pair", "down")):
            if wt is self.layer[key]:
                if self.stage != 2 * index or n != self.n or vec or logits:
                    raise ValueError("Unexpected final-layer GEMM")
                if index == 0:
                    if x.value != self.engine.ctx.value:
                        raise ValueError("Unexpected attention output")
                    x = self.ctx
                n = self.rows
                self.stage += 1
                break
        return self.original(ops, wt, x, y, n, vec, threads, logits, cached=cached)

    def kernel(self, name, blocks, threads, args):
        if self.stage in (1, 5) and name == "residual_norm":
            if (
                blocks != self.n
                or args[1].value != self.engine.res.value
                or args[5:8] != (0, 0, int(self.stage == 5))
            ):
                raise ValueError("Unexpected final residual geometry")
            args = (args[0], self.res, *args[2:])
            blocks = self.rows
            self.stage += 1
        elif self.stage == 3 and name == "activate":
            if threads != 256 or blocks != self.n * (self.ff // 256) or args[2] != self.n:
                raise ValueError("Unexpected final activation geometry")
            args = (*args[:2], self.rows)
            blocks = self.rows * (self.ff // 256)
            self.stage += 1
        return blocks, args


class _Builder:
    def __init__(self, gpu, local, n, cap, info, tail):
        self.gpu, self.local = gpu, local
        self.n, self.cap, self.info = n, cap, info
        self.tail = tail
        self.planes = None

    def __getattr__(self, key):
        return getattr(self.gpu, key)

    def launch(self, name, blocks, threads, *args, **kwargs):
        if self.planes is not None and name != "store_wide":
            raise ValueError("Unpaired prefill K/V staging")
        if name == "restore4":
            w, scales, dst, count = args
            if count % 32 or w.value % 4 or dst.value % 16:
                raise ValueError("W4 prefill alignment")
            self.info["restore_calls"] += 1
            return self.local.launch("restore4_24", (count + 2047) // 2048, 256, *args)
        if name == "kv_pairs":
            k, v, pairs, n = args
            if n != self.n:
                raise ValueError("Unexpected prefill length")
            self.planes = (k, v, pairs)
            return _noop
        if name == "store_wide":
            src, dst, groups, pitch, start, count, layout, dense, ctl = args
            if (
                self.planes is None
                or self.planes[2].value != src.value
                or ctl
                or (groups, pitch, start, count, layout, dense) != (8, self.cap, 0, self.n, 6, 1)
            ):
                raise ValueError("Unexpected prefill cache store")
            k, v, _ = self.planes
            self.planes = None
            self.info["fused_stores"] += 1
            return self.local.launch("planar_k16v8_24", self.n, 256, k, v, dst, pitch)
        if self.tail is not None:
            blocks, args = self.tail.kernel(name, blocks, threads, args)
        return self.gpu.launch(name, blocks, threads, *args, **kwargs)


@contextmanager
def install(engine, *, tail=True):
    """Wrap candidate graph construction only. Close graphs before release(engine)."""
    from shape import SIZE

    if SIZE != "8B" or engine.streams != 1 or 4 not in engine.weights:
        raise ValueError("Requires the single-stream 8B W4 engine")
    if getattr(engine, "_prefill24_active", False):
        raise ValueError("Nested prefill installation")
    gpu = engine.gpu
    if not hasattr(engine, "_prefill24_module"):
        engine._prefill24_module = _load(gpu)
    _, local, compiler = engine._prefill24_module
    info = dict(
        compiler,
        restore_calls=0,
        fused_stores=0,
        extra_weight_bytes=0,
        tail_enabled=tail,
        tail_plans=0,
        tail_rows=_Tail.rows,
    )
    original = engine.operations
    custom = "operations" in vars(engine)

    def operations(route, n, step):
        if step or route.packed != 4 or route.kv != "k16v8":
            return original(route, n, step)
        trim = _Tail(engine, n) if tail and n >= 512 else None
        builder = _Builder(gpu, local, n, engine.cap, info, trim)
        custom_linear = "linear" in vars(engine)
        if trim is not None:
            engine.linear = trim.linear
        engine.gpu = builder
        try:
            ops = original(route, n, step)
            if builder.planes is not None:
                raise ValueError("Missing prefill cache write")
            if trim is not None:
                if trim.stage != 6:
                    raise ValueError("Incomplete final layer")
                info["tail_plans"] += 1
            return [op for op in ops if op is not _noop]
        finally:
            engine.gpu = gpu
            if trim is not None:
                if custom_linear:
                    engine.linear = trim.original
                else:
                    del engine.linear

    engine._prefill24_active = True
    engine.operations = operations
    try:
        yield info
    finally:
        if custom:
            engine.operations = original
        else:
            del engine.operations
        del engine._prefill24_active


def release(engine):
    """Unload only after *all* graphs constructed under install have closed."""
    if getattr(engine, "_prefill24_active", False):
        raise ValueError("Close the prefill installation before releasing it")
    if hasattr(engine, "_prefill24_module"):
        engine.gpu.sync()
        engine.gpu.call("cuModuleUnload", engine._prefill24_module[0])
        del engine._prefill24_module
