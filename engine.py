"""Resident Qwen3 inference. The device owns all intermediate state and the token cursor."""

from ctypes import c_void_p as Ptr
from dataclasses import dataclass
import numpy as np
from native import at
from policy import FORMATS, WIDTHS, persistent_bytes
from model.qwen import VOCAB
from shape import D, FF, HEADS, Q, LAYERS, PAIR, S, validate


def require(ok, message):
    if not ok:
        raise ValueError(message)


def ceil(n, k):
    return (n + k - 1) // k


def split12(matrix):
    """Two planes. Values at magnitude >= 2 or rounding to 2 are unsupported."""
    low = np.empty(matrix.shape, np.uint8)
    high = np.empty((matrix.shape[0], matrix.shape[1] // 4), "<u2")
    for start in range(0, len(matrix), 1024):
        raw = matrix[start : start + 1024].astype("<f2").view("<u2")
        absbits = raw & 32767
        # Round to nearest with ties to even. BF16 normal values have three zero low bits.
        if (absbits >= 0x3FFC).any():
            raise ValueError("Unsupported weight outside the 12-bit encoding")
        rounded = (absbits + 3 + ((absbits >> 3) & 1)) >> 3
        low[start : start + len(raw)] = rounded.astype(np.uint8)
        nibble = (rounded >> 8) | ((raw >> 12) & 8)
        high[start : start + len(raw)] = (
            nibble[:, 0::4]
            | (nibble[:, 1::4] << 4)
            | (nibble[:, 2::4] << 8)
            | (nibble[:, 3::4] << 12)
        )
    return low, high


def group8(matrix, four=False):
    """Round scales before the symmetric code assignment, excluding the minimum code."""
    gsize, limit = (32, 7) if four else (128, 127)
    flat = matrix.reshape(-1, gsize)
    half = np.empty(len(flat), dtype="<f2")
    codes = np.empty(matrix.shape, dtype=np.int8).reshape(-1, gsize)
    for i in range(0, len(flat), 16384):
        part = flat[i : i + 16384].astype(np.float32)
        peak = np.abs(part).max(axis=1)
        scale = np.where(peak == 0, 1.0, np.maximum(2**-24, peak / limit)).astype("<f2")
        if not np.isfinite(scale).all():
            raise ValueError("Invalid scale")
        half[i : i + len(part)] = scale
        codes[i : i + len(part)] = np.clip(
            np.rint(part / scale.astype("f")[:, None]), -limit, limit
        )
    if four:
        u = codes.view(np.uint8)
        return ((u[:, ::2] & 15) | (u[:, 1::2] << 4)).copy(), half
    return codes.reshape(matrix.shape), half


@dataclass
class Weight:
    w: Ptr
    s: Ptr
    rows: int
    cols: int
    q: int


class Weights:
    def __init__(self, gpu, model, packed):
        start = sum(gpu.sizes.values())
        self.packed = packed

        def weight(matrix):
            m, k = matrix.shape
            require(k % 128 == 0 and m % 32 == 0, "Weight alignment")
            if packed == 12:
                low, high = split12(matrix)
                return Weight(gpu.upload(low), gpu.upload(high), m, k, 12)
            if packed:
                four = packed == 4 and m != VOCAB
                a, s = group8(matrix, four)
                return Weight(gpu.upload(a), gpu.upload(s), m, k, 4 if four else 1)
            return Weight(gpu.upload(matrix.astype("<f2")), Ptr(), m, k, False)

        validate(model.config)
        self.embedding = weight(model.embedding)
        self.head = self.embedding if S.tied else weight(model.output)
        self.norm = gpu.upload(model.norm)
        self.layers = []
        for r in model.layers:
            self.layers.append(
                dict(
                    norm=gpu.upload(r["input_layernorm"]),
                    post=gpu.upload(r["post_attention_layernorm"]),
                    qnorm=gpu.upload(r["self_attn.q_norm"]),
                    knorm=gpu.upload(r["self_attn.k_norm"]),
                    qkv=weight(np.concatenate([r[f"self_attn.{t}_proj"] for t in "qkv"])),
                    attn=weight(r["self_attn.o_proj"]),
                    pair=weight(np.concatenate([r["mlp.gate_proj"], r["mlp.up_proj"]])),
                    down=weight(r["mlp.down_proj"]),
                )
            )
        self.nbytes = sum(gpu.sizes.values()) - start


@dataclass(frozen=True)
class Route:
    name: str
    packed: int
    kv: str
    projection: int = 0
    shared: int = 2
    splits: int = 64
    threads: int = 128
    cached: bool = False

    def __post_init__(self):
        require(self.kv in ("cudnn", "fp16", "k8v6", "k8v8", "k16v6", "k16v8"), "KV format")
        require(self.packed in (0, 1, 4, 12), "Weight precision")
        require(
            self.projection in (0, 1, 2, 4) and (not self.packed or self.projection), "Projection"
        )
        require(self.shared in (1, 2) and self.splits in (4, 8, 16, 32, 64, 128), "Schedule")
        require(self.threads in (64, 128, 256), "Block size")

    @property
    def layout(self):
        return 0 if self.kv == "cudnn" else FORMATS.index(self.kv)

    def cache_bytes(self, cap):
        return LAYERS * persistent_bytes(FORMATS[self.layout], 8, cap)


class Engine:
    """One stream. The comparison harness reuses a single arena between exclusive plans."""

    def __init__(
        self, lib, model, cap, packed=(False, True), storage="fp16", *, lanes=1, streams=1
    ):
        require(lanes in (1, 2, 4, 8) and streams in (1, lanes), "Invalid verifier width")
        self.lanes = lanes
        self.streams = streams
        self.prefill_slot = 0
        require(
            type(cap) is int and 128 <= cap <= 16912 and cap % 16 == 0, "capacity multiple of 16"
        )
        self.lib = lib
        self.gpu = g = lib.gpu
        self.cap = cap
        self.weights = {flag: Weights(g, model, flag) for flag in packed}
        self.kv_stride = persistent_bytes(storage, 8, cap)
        self.cache = [g.alloc(self.kv_stride * streams) for _ in range(LAYERS)]
        self.arenas = self.cache.copy()
        self.pred = g.alloc(lanes * 4)
        self.results = g.alloc((cap + 1) * streams * 4)
        self.ctl = g.alloc((cap + 17) * 4)
        self.res = g.alloc(cap * D * 4)
        self.u = g.alloc(cap * D * 2)
        self.temp = g.alloc(cap * PAIR * 2)
        self.ff = g.alloc(cap * FF * 2)
        self.q = g.alloc(cap * Q * 2)
        self.ctx = g.alloc(cap * Q * 2)
        self.k = g.alloc(cap * 1024 * 2)
        self.v = g.alloc(cap * 1024 * 2)
        self.pairs = g.alloc(cap * 2048 * 2)
        self.restored = g.alloc(PAIR * D * 2) if any(self.weights) else Ptr()
        self.splits = g.alloc(lanes * HEADS * 128 * 512)
        self.meta = g.alloc(lanes * HEADS * 128 * 8)
        self.logits = g.alloc(lanes * VOCAB * 4)
        self.maxima = g.alloc(lanes * 256 * 8)
        self.rope = g.alloc(cap * 64 * 8)
        g.launch("make_rope", cap // 4, 256, self.rope, cap)()
        self.workspace = g.alloc(32 << 20)
        self.decoder = None
        self.prefills = {}
        self.owner = None
        self.prefill_weights = {}
        self.allocated = sum(g.sizes.values())
        g.sync()

    def init(self, prefix, targets=(), goal=0, stop=False):
        n = len(prefix)
        require(
            0 < n <= self.cap and n + max(0, len(targets) - 1) <= self.cap,
            "Input exceeds allocation",
        )
        require(
            goal == 0 or (not len(targets) and n <= goal <= self.cap), "Invalid generation target"
        )
        tokens = list(prefix) + list(targets)
        require(all(type(t) is int and 0 <= t < VOCAB for t in tokens), "Invalid token")
        data = np.zeros(self.cap + 17, dtype=np.int32)
        data[0:2] = [n - 1, int(bool(len(targets)))]
        data[4] = n
        data[5] = goal
        data[8] = 1
        data[11] = int(stop)
        data[16 : 16 + len(tokens)] = tokens
        self.gpu.write(self.ctl, data)

    def state(self):
        s = self.gpu.read(self.ctl, (self.cap + 17,), np.int32)
        if s[2] or not 1 <= s[0] <= self.cap:
            raise ArithmeticError(f"Device fault {s[2]} at position {s[0]}")
        return s

    def attention(self, n, step):
        if step and self.decoder is not None:
            return self.decoder
        if not step and n in self.prefills:
            return self.prefills[n]
        op = self.lib.attention(1 if step else n, self.cap, step)
        require(op.workspace <= 32 << 20, "cuDNN workspace")
        if step:
            self.decoder = op
            # Calibration is independent of request data. Use the same mid-length for all routes.
            self.init([1] * (self.cap // 2))
            for p, size in [(self.q, 2 * Q), (self.k, self.cap * 2048), (self.v, self.cap * 2048)]:
                self.gpu.call("cuMemsetD8Async", p, 0, size, self.gpu.stream)
            op.tune(self.q, self.k, self.v, self.ctx, self.ctl, self.workspace)
        else:
            self.prefills[n] = op
        return op

    def linear(self, ops, wt, x, y, n, vec, threads, logits=False, *, cached=False):
        g = self.gpu
        m, k = wt.rows, wt.cols
        if n == 1 and vec:
            ops.append(
                g.launch(
                    f"proj_{int(wt.q)}_{vec}",
                    ceil(m * 32, threads),
                    threads,
                    wt.w,
                    wt.s,
                    x,
                    y,
                    m,
                    k,
                    int(logits),
                )
            )
        else:
            data = wt.w
            if cached and wt.w.value in self.prefill_weights:
                data = self.prefill_weights[wt.w.value]
            elif wt.q:
                require(m * k <= PAIR * D, "Unexpected unpack size")
                data = self.restored
                ops.append(
                    g.launch(
                        {4: "restore4", 1: "restore", 12: "restore12"}[wt.q],
                        ceil(m * k, 1024),
                        256,
                        wt.w,
                        wt.s,
                        data,
                        m * k,
                    )
                )
            ops.append(self.lib.projection(data, x, y, m, n, k, float_out=logits))

    def operations(self, route, n, step):
        g = self.gpu
        native = route.kv == "cudnn"
        layout = route.layout
        ctrl = self.ctl
        w = self.weights[route.packed]
        s = 1 if step else n
        plan = self.attention(n, step) if native or not step else None
        ops = []

        def run(name, blocks, threads, *a):
            ops.append(g.launch(name, blocks, threads, *a))

        if not step:
            run("init_request", 1, 1, ctrl, n)
        run(
            "residual_norm",
            s,
            256,
            w.embedding.w,
            self.res,
            self.u,
            w.layers[0]["norm"],
            ctrl,
            {0: 1, 1: 2, 12: 3}[w.embedding.q],
            int(step),
            0,
            w.embedding.s,
        )
        for i, r in enumerate(w.layers):
            vec = route.projection if step else 0
            self.linear(
                ops, r["qkv"], self.u, self.temp, s, vec, route.threads, cached=route.cached
            )
            cache = self.cache[i]
            k, v = (cache, at(cache, self.cap * 2048)) if native else (self.k, self.v)
            run(
                "head_norm_rope",
                (HEADS + 8) * s,
                128,
                self.temp,
                self.q,
                k,
                v,
                r["qnorm"],
                r["knorm"],
                self.rope,
                ctrl,
                int(step),
                int(native),
            )
            if not step or native:
                ops.append(plan.bind(self.q, k, v, self.ctx, ctrl, self.workspace))
            if not native:
                run("kv_pairs", s, 256, k, v, self.pairs, s)
                gain = at(cache, 8 * self.cap * WIDTHS[layout]) if layout in (3, 4) else Ptr()
                if self.streams > 1 and layout in (3, 4):
                    gain = at(
                        self.arenas[i],
                        8 * self.cap * WIDTHS[layout] * self.streams + self.prefill_slot * 4096,
                    )
                control = ctrl if step else Ptr()
                a = (self.pairs, cache, 8, self.cap, 0, s)
                if layout == 0:
                    run("store16", 2 * s, 128, *a, control)
                elif layout in (3, 4):
                    if not step:
                        run("fit", 8, 128, self.pairs, gain, s, 128)
                    run("store6", 2 * s, 128, *a, layout, gain, 1, control)
                else:
                    run("store_wide", 2 * s, 128, *a, layout, 1, control)
                if step:
                    run(
                        f"active_{layout}_{route.shared}",
                        HEADS * route.splits // (4 * route.shared),
                        128,
                        self.q,
                        cache,
                        self.splits,
                        self.meta,
                        ctrl,
                        self.cap,
                        route.splits,
                        gain,
                    )
                    run("half_merge", HEADS, 256, self.splits, self.meta, self.ctx, route.splits)
            self.linear(
                ops, r["attn"], self.ctx, self.temp, s, vec, route.threads, cached=route.cached
            )
            run(
                "residual_norm",
                s,
                256,
                self.temp,
                self.res,
                self.u,
                r["post"],
                ctrl,
                0,
                0,
                0,
                Ptr(),
            )
            self.linear(
                ops, r["pair"], self.u, self.temp, s, vec, route.threads, cached=route.cached
            )
            run("activate", FF // 256 * s, 256, self.temp, self.ff, s)
            self.linear(
                ops, r["down"], self.ff, self.temp, s, vec, route.threads, cached=route.cached
            )
            last = i == LAYERS - 1
            gain = w.norm if last else w.layers[i + 1]["norm"]
            run(
                "residual_norm",
                s,
                256,
                self.temp,
                self.res,
                self.u,
                gain,
                ctrl,
                0,
                0,
                int(last),
                Ptr(),
            )
        self.linear(ops, w.head, self.u, self.logits, 1, route.projection, route.threads, True)
        run("pick", 256, 256, self.logits, self.maxima, ctrl, 0)
        run("pick", 1, 256, self.logits, self.maxima, ctrl, 1)
        return ops

    def prepare(self, route, prefix):
        return Request(self, route, prefix)


class Request:
    def __init__(self, engine, route, prefix):
        self.engine = e = engine
        self.route = route
        self.n = n = len(prefix)
        require(1 <= n < e.cap and (route.kv == "cudnn" or n >= route.splits), "Invalid prefix")
        require(route.layout not in (3, 4) or n >= 128, "K8 needs 128 calibration rows")
        require(route.cache_bytes(e.cap) <= LAYERS * e.kv_stride, "Insufficient KV arena")
        self.releases = []
        self.active = True
        e.owner = None
        self.gpu = g = e.gpu
        self.prefill_ops = e.operations(route, n, False)
        self.decode_ops = e.operations(route, n, True)
        try:
            e.init(prefix)
            for op in self.prefill_ops + self.decode_ops:
                op()
            g.sync()
            e.state()
            self.prefill, release = g.capture(self.prefill_ops, 1)
            self.releases.append(release)
            self.decode, release = g.capture(self.decode_ops, 1)
            self.releases.append(release)
        except BaseException:
            self.close()
            raise

    def start(self, prefix, targets=()):
        require(self.active and self.n == len(prefix), "Unexpected prefix length or closed graph")
        self.engine.init(prefix, targets)
        self.engine.owner = self
        self.max_steps = len(targets) - 1 if len(targets) else self.engine.cap - self.n
        self.prefill()

    def advance(self, n=1):
        require(self.active and self.engine.owner is self, "Cache ownership lost")
        require(type(n) is int and 0 <= n <= self.max_steps, "Token limit")
        for _ in range(n):
            self.decode()
        self.max_steps -= n

    def generate(self, prefix, count):
        require(
            type(count) is int and 1 <= count <= self.engine.cap - self.n + 1, "Generation length"
        )
        self.start(prefix)
        self.advance(count - 1)
        state = self.engine.state()
        require(state[0] == self.n + count - 1, "Missed token update")
        return state[16 + self.n : 16 + self.n + count].tolist()

    def score(self, prefix, targets):
        require(len(targets) > 0, "Empty target sequence")
        self.start(prefix, targets)
        for i in range(len(targets)):
            if i:
                self.advance()
            z = self.gpu.read(self.engine.logits, (VOCAB,), np.float32)
            state = self.engine.state()
            require(
                state[0] == self.n + i and int(z.argmax()) == state[3], "Cursor or argmax mismatch"
            )
            yield z

    def close(self):
        if self.active:
            self.gpu.sync()
            if self.engine.owner is self:
                self.engine.owner = None
            for f in reversed(self.releases):
                f()
            self.active = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
