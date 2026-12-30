"""Causal multi-position verification and independent multi-stream decoding."""

from ctypes import byref, c_int32, c_void_p as Ptr
from time import perf_counter_ns
import numpy as np
from native import at
from shape import HEADS, FF, LAYERS
from adaptive import Adaptive
from engine import ceil, require, WIDTHS


def kernel_list(e, r, b, parallel, bank=None):
    require(
        b in (2, 4, 8) and b <= e.lanes and e.streams == (b if parallel else 1),
        "Incorrect allocation",
    )
    require(
        (r.packed, r.kv) in ((12, "k16v8"), (4, "k8v6"), (4, "k16v8"))
        and r.projection == 2
        and r.shared == 2,
        "Unsupported path",
    )
    require(r.cache_bytes(e.cap) <= LAYERS * e.kv_stride, "Insufficient storage")
    g = e.gpu
    ops = []
    ctrl = e.ctl
    w = e.weights[r.packed]

    def run(name, blocks, threads, *p, rows=1):
        ops.append(g.launch(name, blocks, threads, *p, rows=rows))

    def mv(a, x, y, logits=0):
        width = 8 if a.q == 1 else a.q
        threads = 128 if width == 12 else 64
        name = f"many_{b}_{width}"
        if bank is not None and bank.variant in ("vector", "draft", "nova") and width == 12:
            require(width == 12 and a.cols % 256 == 0, "Invalid aligned W12 matrix")
            name, threads = {2: ("lane_2_1_1", 64), 4: ("lane_4_0_2", 64), 8: ("lane_8_1_2", 128)}[
                b
            ]
        elif bank is not None and bank.variant == "nova" and width == 4:
            require(a.cols % 256 == 0, "Invalid aligned W4 matrix")
            name = f"aligned_{b}_4"
            threads = 128 if b == 8 and a.rows > 4096 else 256
        run(
            name,
            ceil(a.rows * 32, threads),
            threads,
            a.w,
            a.s,
            x,
            y,
            a.rows,
            a.cols,
            logits,
        )

    if bank is not None and bank.variant in ("draft", "nova"):
        run("propose23", 1, 256, ctrl, b, 24, e.ngrams, e.ngram_count)
    elif bank is not None and bank.variant in ("prior", "vector"):
        run("propose22", 1, 256, ctrl, b, 24, e.draft_table)
    elif not parallel:
        run("suffix", 1, 256, ctrl, b, 24)
    run(
        "residual_norm",
        b,
        256,
        w.embedding.w,
        e.res,
        e.u,
        w.layers[0]["norm"],
        ctrl,
        3 if r.packed == 12 else 2,
        1,
        0,
        w.embedding.s,
    )
    for i, layer in enumerate(w.layers):
        mv(layer["qkv"], e.u, e.temp)
        run(
            "head_norm_rope",
            (HEADS + 8) * b,
            128,
            e.temp,
            e.q,
            e.k,
            e.v,
            layer["qnorm"],
            layer["knorm"],
            e.rope,
            ctrl,
            1 if parallel else 2,
            0,
        )
        run("batch_pairs" if parallel else "kv_pairs", b, 256, e.k, e.v, e.pairs, b)
        cache = e.arenas[i]
        groups, count = (8 * b, 1) if parallel else (8, b)
        scales = Ptr()
        if r.layout == 6:
            run("store_wide", 2 * b, 128, e.pairs, cache, groups, e.cap, 0, count, 6, 1, ctrl)
        else:
            scales = at(cache, groups * e.cap * WIDTHS[3])
            run("store6", 2 * b, 128, e.pairs, cache, groups, e.cap, 0, count, 3, scales, 1, ctrl)
        args = (e.q, cache, e.splits, e.meta, ctrl, e.cap, r.splits)
        if parallel:
            run(f"streams_{r.layout}", HEADS // 8 * r.splits * b, 128, *args, b, scales)
        else:
            run(f"check_prefix_{r.layout}", HEADS // 8 * r.splits, 128, *args, scales, rows=b)
        run("half_merge", HEADS * b, 256, e.splits, e.meta, e.ctx, r.splits)
        mv(layer["attn"], e.ctx, e.temp)
        run("residual_norm", b, 256, e.temp, e.res, e.u, layer["post"], ctrl, 0, 0, 0, Ptr())
        mv(layer["pair"], e.u, e.temp)
        run("activate", FF // 256 * b, 256, e.temp, e.ff, b)
        mv(layer["down"], e.ff, e.temp)
        gain = w.norm if i + 1 == len(w.layers) else w.layers[i + 1]["norm"]
        run("residual_norm", b, 256, e.temp, e.res, e.u, gain, ctrl, 0, 0, 0, Ptr())
    mv(w.head, e.u, e.logits, 1)
    for last in (0, 1):
        run("multi_pick", 1 if last else 256, 256, e.logits, e.maxima, e.pred, ctrl, last, rows=b)
    if parallel:
        run("batch_advance", 1, 1, ctrl, e.results, e.pred, b, e.cap + 1)
    else:
        run("commit", 1, 1, ctrl, e.pred, b)
    return ops


def draft_table():
    """Expand the public transition prior once, without model or evaluation data."""
    from width22 import PRIOR, DEFAULT

    nxt = np.full(151936, DEFAULT, dtype=np.int32)
    for source, target in PRIOR.items():
        require(0 <= source < len(nxt) and 0 <= target < len(nxt), "Invalid transition")
        nxt[source] = target
    cols = [nxt]
    for _ in range(6):
        cols.append(nxt[cols[-1]])
    return np.stack(cols, axis=1)


class DecodeBank:
    """Reuse single-stream decode graphs across prompt lengths on one W12 or W4 engine.

    Prefill plans remain private. Decode kernels obtain their position from ctl.
    Inserting the final copy into each graph allows one stream wait per decision.
    Close all dependent programs before releasing the bank.
    """

    def __init__(self, engine, *, pinned=True, variant="base"):
        require(
            variant in ("base", "prior", "vector", "draft", "nova"),
            "Unsupported verification variant",
        )
        self._variant = variant
        self.e = engine
        self.host = Ptr()
        self.status = None
        self.cache = {}
        self.live = False
        self.pinned = pinned
        self.closed = False

    @property
    def variant(self):
        return self._variant

    def __enter__(self):
        require(not self.closed and not self.live and self.e.streams == 1, "Invalid decode bank")
        if self.variant in ("draft", "nova") and not hasattr(self.e, "ngrams"):
            from draft23 import gpu_table

            values = np.frombuffer(gpu_table(), dtype="<u4").reshape(-1, 10)
            require(
                0 < len(values) <= 1 << 20
                and not values[0, :2].any()
                and (values[:, 2] <= 1).all()
                and (values[:, 3:] < 151936).all(),
                "Invalid proposals",
            )
            self.e.ngrams = self.e.gpu.upload(values)
            self.e.ngram_count = len(values)
        if self.variant in ("prior", "vector") and not hasattr(self.e, "draft_table"):
            self.e.draft_table = self.e.gpu.upload(draft_table())
        if self.pinned:
            self.e.gpu.call("cuMemHostAlloc", byref(self.host), 32, 0)
            self.status = (c_int32 * 8).from_address(self.host.value)
        self.live = True
        return self

    def copy(self):
        g = self.e.gpu
        g.call("cuMemcpyDtoHAsync_v2", self.host, self.e.ctl, 32, g.stream)

    def bind(self, route, width, build):
        require(self.live, "Closed decode bank")
        key = (route, width)
        if key not in self.cache:
            seq = build()
            if self.pinned:
                seq.append(self.copy)
            self.cache[key] = self.e.gpu.capture(seq, 1)
        return self.cache[key][0]

    def __exit__(self, *exc):
        self.e.gpu.sync()
        self.live = False
        self.closed = True
        try:
            for _, free in self.cache.values():
                free()
        finally:
            self.cache.clear()
            self.status = None
            if self.host:
                self.e.gpu.call("cuMemFreeHost", self.host)
                self.host = Ptr()


class Program:
    """A fixed prefix length. Each invocation starts an exclusive request on the arena."""

    def __init__(self, e, r, n, widths=(), parallel=False, *, bank=None):
        self.bank = bank
        if bank is not None:
            require(
                bank.live
                and bank.e is e
                and not parallel
                and r.packed in (4, 12)
                and r.kv == "k16v8",
                "Incompatible decode bank",
            )
        self.e = e
        self.r = r
        self.n = n
        self.parallel = parallel
        self.widths = tuple(widths)
        self.release = []
        self.live = True
        self.goal = None
        self.prefills = []
        self.graphs = {}
        if e.owner is not None:
            e.gpu.sync()
        e.owner = None
        require(4 <= n < e.cap and n >= r.splits and (r.layout != 3 or n >= 128), "Prefix shape")
        require(
            r.kv in ("k16v8", "k8v6") and r.cache_bytes(e.cap) <= LAYERS * e.kv_stride,
            "Cache storage",
        )
        require(
            (parallel and e.streams > 1 and self.widths == (e.streams,))
            or (not parallel and e.streams == 1),
            "Stream count",
        )

        def capture(seq):
            op, free = e.gpu.capture(seq, 1)
            self.release.append(free)
            return op

        try:
            # Warm the prompt operation before capture, with valid private inputs.
            for j in range(e.streams):
                off = j * 8 * e.cap * WIDTHS[r.layout]
                e.prefill_slot = j
                e.cache = [at(p, off) for p in e.arenas]
                seq = e.operations(r, n, False)
                if parallel:
                    seq.append(e.gpu.launch("collect", 1, 1, e.ctl, e.results, j, e.cap + 1))
                    if j + 1 == e.streams:
                        seq.append(
                            e.gpu.launch(
                                "batch_start", 1, 1, e.ctl, e.results, n, e.streams, e.cap + 1
                            )
                        )
                if not j:
                    e.init([1] * n)
                    for fn in seq:
                        fn()
                    e.state()
                if bank is not None and bank.pinned:
                    seq.append(bank.copy)
                self.prefills.append(capture(seq))
            e.cache = e.arenas
            e.prefill_slot = 0

            def decode(b):
                def build():
                    return (
                        e.operations(r, n, True) if b == 1 else kernel_list(e, r, b, parallel, bank)
                    )

                return capture(build()) if bank is None else bank.bind(r, b, build)

            if not parallel:
                self.graphs[1] = decode(1)
            for b in self.widths:
                self.graphs[b] = decode(b)
        except BaseException:
            self.close()
            raise
        finally:
            e.cache = e.arenas
            e.prefill_slot = 0

    def begin(self, prefixes, count, stop=False):
        e = self.e
        require(
            self.live
            and (self.bank is None or self.bank.live)
            and type(count) is int
            and count > 0
            and self.n + count + max(self.widths or (1,)) - 2 <= e.cap,
            "Count exceeds allocation",
        )
        require(
            len(prefixes) == e.streams and all(len(p) == self.n for p in prefixes), "Prefix length"
        )
        if e.owner is not None:
            e.gpu.sync()
        e.owner = None
        self.goal = None
        goal = self.n + count - 1
        for j, (p, pre) in enumerate(zip(prefixes, self.prefills)):
            if j:
                e.gpu.sync()
            e.init(p, goal=goal, stop=stop)
            pre()
        self.goal = goal
        e.owner = self

    def decode(self, mode):
        e = self.e
        require(
            e.owner is self
            and self.live
            and self.goal is not None
            and (self.bank is None or self.bank.live),
            "Inactive request",
        )
        cur = self.n
        goal = self.goal
        self.goal = None
        trace = []
        if self.parallel or mode == 1:
            op = self.graphs[e.streams if self.parallel else 1]
            for _ in range(goal - cur):
                op()
        else:
            require(
                mode in self.widths
                or (mode in ("auto", "adaptive") and {2, 4, 8}.issubset(self.widths)),
                "Uncaptured width",
            )
            misses = 0
            policy = Adaptive() if mode == "adaptive" else None
            hot = False
            while cur < goal:
                b = (
                    mode
                    if mode != "auto"
                    else min(
                        8 if hot else (2 if self.n >= 4096 else 4),
                        8 if goal - cur > 4 else (4 if goal - cur > 2 else 2),
                    )
                )
                if policy is not None:
                    b, n = policy.choose(goal - cur)
                    if b == 1:
                        for _ in range(n):
                            self.graphs[1]()
                        trace.append([1, n, 0])
                        policy.observe(1, n)
                        cur += n
                        continue
                if mode == "auto" and misses >= 4 and self.n >= 4096:
                    # Back off for a short segment after consecutive unsuccessful proposals.
                    n = min(6, goal - cur)
                    for _ in range(n):
                        self.graphs[1]()
                    trace.append([1, n, 0])
                    cur += n
                    misses = 0
                    continue
                self.graphs[b]()
                header = e.gpu.read(e.ctl, (8,), np.int32)
                if header[2]:
                    raise ArithmeticError("Device error")
                pos = int(header[0])
                require(
                    cur < pos <= min(cur + b, goal) and header[6] == pos - cur, "Invalid commit"
                )
                misses = misses + 1 if pos - cur == 1 else 0
                hot = pos - cur == b
                if policy is not None:
                    policy.observe(b, pos - cur)
                trace.append([b, pos - cur, int(header[7])])
                cur = pos
        return trace

    def finish(self, count):
        e = self.e
        require(self.live and e.owner is self and self.goal is None, "Unfinished request")
        state = e.state()
        require(state[0] == self.n + count - 1, "Invalid final cursor")
        if self.parallel:
            ids = e.gpu.read(e.results, (e.streams, e.cap + 1), np.int32)[:, :count]
        else:
            ids = state[16 + self.n : 16 + self.n + count][None, :]
        require(((ids >= 0) & (ids < 151936)).all(), "Invalid output IDs")
        e.owner = None
        return ids.tolist()

    def execute(self, prefixes, count, mode):
        g = self.e.gpu
        a = perf_counter_ns()
        self.begin(prefixes, count)
        g.sync()
        b = perf_counter_ns()
        trace = self.decode(mode)
        g.sync()
        c = perf_counter_ns()
        ids = self.finish(count)
        d = perf_counter_ns()
        return dict(
            ids=ids,
            prefill_us=(b - a) / 1e3,
            decode_us=(c - b) / 1e3,
            wall_us=(d - a) / 1e3,
            trace=trace,
        )

    def close(self):
        if self.live:
            self.live = False
            self.e.gpu.sync()
            if self.e.owner is self:
                self.e.owner = None
            for free in reversed(self.release):
                free()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
