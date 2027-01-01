"""Host tests for the independent v2.5 prefill path. No GPU context required."""

from ctypes import c_void_p as P
from itertools import count
import json
import os
import random
from struct import pack, unpack
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import prefill25 as candidate
else:
    import prefill25 as candidate


def matrices():
    ids = count(4096, 4096)

    def weight(rows, cols):
        return SimpleNamespace(rows=rows, cols=cols, q=4, w=P(next(ids)), s=P(64))

    return [
        dict(
            qkv=weight(6144, 4096),
            attn=weight(4096, 4096),
            pair=weight(24576, 4096),
            down=weight(4096, 12288),
            norm=P(16),
            post=P(32),
            qnorm=P(48),
            knorm=P(64),
        )
        for _ in range(36)
    ]


def fp32(x):
    return unpack("<f", pack("<f", x))[0]


def tree(values):
    for mask in (16, 8, 4, 2, 1):
        values = [fp32(x + values[i ^ mask]) for i, x in enumerate(values)]
    return values


class Design(unittest.TestCase):
    def test_admission(self):
        layers = matrices()
        original = {layers[0]["qkv"].w.value: P(128)}
        reserve, mb = candidate.RESERVE, 1 << 20
        self.assertEqual(list(candidate.plan(layers, original, reserve - 1)), [])
        chosen = list(candidate.plan(layers, original, reserve + 129 * mb))
        self.assertEqual([size // mb for _, size in chosen], [32, 96])
        self.assertFalse(any(w.w.value in original for w, _ in chosen))
        limited = list(candidate.plan(layers, original, 9 << 30, 48 * mb))
        self.assertEqual(sum(size for _, size in limited), 32 * mb)
        for budget in (True, -1, candidate.BUDGET + 1):
            with self.assertRaises(ValueError):
                list(candidate.plan(layers, original, 9 << 30, budget))

    def test_reduction_tree(self):
        rng = random.Random(1901)
        for _ in range(100):
            xs = [unpack("<e", pack("<H", rng.randrange(0x7C00)))[0] for _ in range(128)]
            trees = [tree([fp32(v * v) for v in xs[j : j + 32]]) for j in range(0, 128, 32)]
            reference = tree([s[0] for s in trees] + [0.0] * 28)[0]
            for a, b, c, d in zip(*trees):
                self.assertEqual(reference, fp32(fp32(a + c) + fp32(b + d)))

    def test_layout(self):
        for row in (0, 1, 127, 1023, 2047, 4095, 8191):
            for block in range(row * 5, row * 5 + 5):
                for thread in range(256):
                    head = block % 5 * 8 + thread // 32
                    lane = thread % 32
                    for i in range(4):
                        j = lane + 32 * i
                        self.assertEqual(j ^ 64, lane + 32 * (i ^ 2))
                        self.assertEqual(j % 64, lane + 32 * (i % 2))
                        if head >= 32:
                            self.assertEqual(head * 128 + j + 1024, 5120 + (head - 32) * 128 + j)
            for block in range(row * 12, row * 12 + 12):
                for lane in (0, 255):
                    i = block * 256 + lane
                    offset = i + block // 12 * 3072
                    self.assertEqual(offset * 4, row * 24576 + (i * 4) % 12288)
                    self.assertEqual((offset + 3072) * 4, row * 24576 + (i * 4) % 12288 + 12288)

    @unittest.skipUnless(os.environ.get("X288_TEST_NVRTC"), "Set X288_TEST_NVRTC=1 to compile")
    def test_ptx(self):
        from device import compile_cuda

        ptx, _ = compile_cuda(candidate.source(), 89)
        head = ptx.value.split(b".entry head_rope25(")[1].split(b"\n}")[0]
        self.assertIn(b".entry activate25(", ptx.value)
        self.assertGreaterEqual(head.count(b"fma.rn.f32"), 5)
        self.assertNotIn(b"bar.sync", head)


class GPU:
    def __init__(self):
        self.info = {"capability": 89}
        self.kernels = {}
        self.allocations = []
        self.sizes = {}
        self.unloads = []

    def launch(self, name, blocks, threads, *args, **kwargs):
        return lambda: (name, blocks, threads, args)

    def alloc(self, size):
        ptr = P(0x10000000 + len(self.allocations) * 4096)
        self.allocations.append(ptr)
        self.sizes[ptr.value] = size
        return ptr

    def sync(self):
        pass

    def call(self, name, *args):
        if name == "cuMemGetInfo_v2":
            args[0]._obj.value = candidate.RESERVE + (256 << 20)
        elif name == "cuModuleLoadData":
            args[0]._obj.value = 25
        elif name == "cuModuleGetFunction":
            args[0]._obj.value = 26
        elif name == "cuModuleUnload":
            self.unloads.append(args[0].value)
        elif name != "cuMemFree_v2":
            raise ValueError(name)


@unittest.skipUnless(os.environ.get("X288_SIZE") == "8B", "Set X288_SIZE=8B for engine tests")
class Integration(unittest.TestCase):
    def setUp(self):
        from engine import Engine, Route
        from cache23 import plan

        self.route = Route("w4kv8", 4, "k16v8", projection=2, cached=True)
        e = self.e = Engine.__new__(Engine)
        self.gpu = e.gpu = GPU()
        e.cap, e.streams = 8464, 1
        e.lib = SimpleNamespace(projection=lambda w, x, y, m, n, k, **kw: lambda: ("gemm", n, w))
        e.attention = lambda n, step: SimpleNamespace(bind=lambda *args: lambda: ("sdpa", n))
        e.cache = [P(512)] * 36
        for idx, key in enumerate(
            "res ctx u ff temp k v q rope ctl pairs restored logits maxima workspace".split()
        ):
            setattr(e, key, P((idx + 1) * 4096))
        layers = matrices()
        vocab = SimpleNamespace(w=P(2048), s=P(128), rows=151936, cols=4096, q=1)
        e.weights = {4: SimpleNamespace(layers=layers, norm=P(16), embedding=vocab, head=vocab)}
        self.base = e.prefill_weights = {w.w.value: P(2048) for w, _ in plan(layers, 9 << 30)}
        e._prefill24_module = (P(24), self.gpu, {})
        compile_stub = patch("device.compile_cuda", return_value=(b"PTX", {}))
        compile_stub.start()
        self.addCleanup(compile_stub.stop)

    def test_production_plans(self):
        e = self.e
        with candidate.install(e) as info:
            for n in (1024, 2048, 4096, 8192):
                ops = [fn() for fn in e.operations(self.route, n, False)]
                heads = [op[1] for op in ops if op[0] == "head_rope25"]
                acts = [op[1] for op in ops if op[0] == "activate25"]
                self.assertEqual(heads, [n * 5] * 36)
                self.assertEqual(acts, [n * 12] * 35 + [128 * 12])
                self.assertEqual([op[1] for op in ops if op[0] == "sdpa"], [n] * 36)
                self.assertEqual([op[1] for op in ops if op[0] == "gemm"], [n] * 141 + [128] * 3)
            with self.assertRaises(ValueError):
                candidate.release(e)
        json.dumps(info)
        self.assertEqual(info["activation_calls"], 144)
        self.assertEqual(info["head_calls"], 144)
        self.assertEqual(info["restore_calls"], 4 * (144 - len(self.base) - info["extra_matrices"]))
        self.assertEqual(sum(self.gpu.sizes.values()), info["extra_weight_bytes"])
        self.assertIs(e.prefill_weights, self.base)
        self.assertIs(e.gpu, self.gpu)
        with candidate.install(e) as second:
            self.assertEqual(len(e.prefill_weights), len(self.base) + second["extra_matrices"])
        candidate.release(e)
        candidate.release(e)
        self.assertEqual(self.gpu.allocations, [])
        self.assertEqual(self.gpu.unloads, [25])
        self.assertEqual(e._prefill24_module[0].value, 24)

    def test_abort_and_fallback(self):
        with self.assertRaisesRegex(RuntimeError, "aborted"):
            with candidate.install(self.e, fast=False, budget=0):
                ops = [fn() for fn in self.e.operations(self.route, 2048, False)]
                self.assertEqual(sum(op[0] == "head_norm_rope" for op in ops), 36)
                self.assertEqual(sum(op[0] == "activate" for op in ops), 36)
                raise RuntimeError("aborted")
        self.assertIs(self.e.prefill_weights, self.base)
        self.assertIs(self.e.gpu, self.gpu)
        candidate.release(self.e)
        self.assertEqual(self.gpu.unloads, [])


if __name__ == "__main__":
    unittest.main()
