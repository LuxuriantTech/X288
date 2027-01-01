"""Host tests for the prefill graph adapter. No CUDA context is created."""

import ctypes
import os
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import prefill24
else:
    import prefill24


def half(bits):
    return struct.unpack("<e", struct.pack("<H", bits))[0]


def permute(a, b, control):
    raw = struct.pack("<II", a, b)
    return bytes(raw[(control >> shift) & 7] for shift in range(0, 16, 4))


class Arithmetic(unittest.TestCase):
    def test_signed_nibbles_and_permutation(self):
        for start in range(16):
            codes = [(start + j) % 16 for j in range(8)]
            word = sum(code << (4 * j) for j, code in enumerate(codes))
            pairs = []
            for shift in range(0, 16, 4):
                pair = ((word >> shift) & 0x000F000F) ^ 0x64086408
                a = half(pair & 65535) - 1032
                b = half(pair >> 16) - 1032
                pairs.append(struct.unpack("<I", struct.pack("<ee", a, b))[0])
            actual = b"".join(
                permute(pairs[j], pairs[j + 1], control)
                for control in (0x5410, 0x7632)
                for j in (0, 2)
            )
            self.assertEqual(struct.unpack("<8e", actual), tuple((c ^ 8) - 8 for c in codes))

    def test_half_product(self):
        # FP16 significands times the integer magnitudes 0..8 fit in FP32.
        # Compare direct rounding with an intervening FP32 round, including
        # subnormal scales, the all-zero group scale, and overflow to infinity.
        def encode(product):
            try:
                return struct.pack("<e", product)
            except OverflowError:
                return struct.pack("<e", float("inf") if product > 0 else -float("inf"))

        for bits in range(0x7C00):
            scale = half(bits)
            for code in range(-8, 8):
                direct = scale * code
                via_float = struct.unpack("<f", struct.pack("<f", direct))[0]
                self.assertEqual(encode(direct), encode(via_float))

    def test_planar_mapping(self):
        for length in (7, 128, 512, 1024, 2048):
            pitch = 2112
            for t in range(length):
                for group in range(8):
                    old_warp = group * length + t
                    old_row = (old_warp // length) * pitch + old_warp % length
                    row = group * pitch + t
                    self.assertEqual(row, old_row)
                    for lane in (0, 11, 12, 23, 24, 31):
                        old_pair = old_warp * 32 + lane // 2
                        src4 = ((old_pair // 32) % length * 8 + old_pair // (32 * length)) * 16
                        src4 += old_pair % 16
                        self.assertEqual(src4 * 2 + lane % 2, t * 256 + group * 32 + lane)

    @unittest.skipUnless(os.environ.get("X288_TEST_NVRTC"), "Set X288_TEST_NVRTC=1 to compile")
    def test_nvrtc(self):
        from device import compile_cuda

        ptx, _ = compile_cuda(prefill24.source(), 89)
        for symbol in (b"restore4_24", b"planar_k16v8_24", b"mul.rn.f16x2"):
            self.assertIn(symbol, ptx.value)


P = ctypes.c_void_p


class FakeGPU:
    def __init__(self):
        self.events = []

    def launch(self, name, blocks, threads, *args, **kwargs):
        return lambda: (name, blocks, threads, args)

    def sync(self):
        self.events.append("sync")

    def call(self, name, module):
        self.events.append((name, module))


class FakeEngine:
    streams, cap, weights = 1, 2112, {4: None}

    def __init__(self):
        self.gpu = FakeGPU()

    def operations(self, route, n, step):
        g = self.gpu
        return [
            g.launch("restore4", 4, 256, P(16), P(32), P(48), 4096),
            g.launch("kv_pairs", n, 256, P(64), P(80), P(96), n),
            g.launch("store_wide", 2 * n, 128, P(96), P(112), 8, self.cap, 0, n, 6, 1, P()),
        ]


class Adapter(unittest.TestCase):
    def setUp(self):
        self.e = FakeEngine()
        self.g = self.e.gpu
        self.r = SimpleNamespace(packed=4, kv="k16v8")
        size = patch("shape.SIZE", "8B")
        loader = patch.object(prefill24, "_load", return_value=(17, FakeGPU(), {}))
        size.start()
        self.loader = loader.start()
        self.addCleanup(size.stop)
        self.addCleanup(loader.stop)

    def test_exclusive_plans(self):
        old = self.e.operations(self.r, 512, False)
        with prefill24.install(self.e, tail=False) as info:
            new = self.e.operations(self.r, 512, False)
            self.assertIs(self.e.gpu, self.g)
            self.assertEqual(info["restore_calls"], 1)
            self.assertEqual(info["fused_stores"], 1)
            self.assertEqual(len(self.e.operations(self.r, 512, True)), 3)
            self.assertEqual(len(self.e.operations(SimpleNamespace(packed=12), 512, False)), 3)
            with self.assertRaises(ValueError):
                prefill24.release(self.e)
            with self.assertRaises(ValueError):
                with prefill24.install(self.e, tail=False):
                    pass
        self.assertEqual([f()[0] for f in old], ["restore4", "kv_pairs", "store_wide"])
        self.assertEqual(
            [f()[:3] for f in new], [("restore4_24", 2, 256), ("planar_k16v8_24", 512, 256)]
        )
        self.assertEqual([p.value for p in new[1]()[3][:3]], [64, 80, 112])
        self.assertEqual(new[1]()[3][-1], self.e.cap)
        self.assertNotIn("operations", vars(self.e))
        with prefill24.install(self.e, tail=False):
            pass
        self.loader.assert_called_once()
        prefill24.release(self.e)
        prefill24.release(self.e)
        self.assertEqual(self.g.events, ["sync", ("cuModuleUnload", 17)])

    @unittest.skipUnless(
        os.environ.get("X288_SIZE") == "8B" and os.environ.get("X288_TEST_NVRTC"),
        "Use the 8B inference environment for engine geometry",
    )
    def test_engine_geometry(self):
        from engine import Engine, Route, Weight
        from shape import D, FF, LAYERS, Q

        class Library:
            def projection(self, w, x, y, m, n, k, float_out=False):
                return lambda: ("gemm", n, m, (x, y))

        e = Engine.__new__(Engine)
        e.gpu, e.lib, e.cap, e.streams = self.g, Library(), 2112, 1
        e.prefill_weights = {}
        e.cache = [P(512)] * LAYERS
        for i, key in enumerate(
            (
                "res",
                "ctx",
                "u",
                "ff",
                "temp",
                "k",
                "v",
                "q",
                "rope",
                "ctl",
                "pairs",
                "restored",
                "logits",
                "maxima",
                "workspace",
            )
        ):
            setattr(e, key, P((i + 1) * 4096))
        e.attention = lambda n, step: SimpleNamespace(bind=lambda *args: lambda: ("sdpa", n))

        def matrix(rows, cols, packing=4):
            return Weight(P(16), P(32), rows, cols, packing)

        layers = [
            dict(
                qkv=matrix(Q + 2048, D),
                attn=matrix(D, Q),
                pair=matrix(2 * FF, D),
                down=matrix(D, FF),
                norm=P(16),
                post=P(32),
                qnorm=P(48),
                knorm=P(64),
            )
            for _ in range(LAYERS)
        ]
        e.weights = {
            4: SimpleNamespace(
                layers=layers, norm=P(64), embedding=matrix(151936, D, 1), head=matrix(151936, D, 1)
            )
        }
        route = Route("w4kv8", 4, "k16v8", projection=2, cached=True)
        for n, tail in (
            (128, True),
            (511, True),
            (512, True),
            (1024, True),
            (2048, True),
            (2048, False),
        ):
            with prefill24.install(e, tail=tail) as info:
                ops = [fn() for fn in e.operations(route, n, False)]
            active = tail and n >= 512
            rows = 128 if active else n
            self.assertEqual(info["tail_plans"], int(active))
            self.assertEqual(info["fused_stores"], LAYERS)
            self.assertEqual(info["restore_calls"], 4 * LAYERS)
            self.assertNotIn("linear", vars(e))
            self.assertIs(e.gpu, self.g)
            gemms = [op for op in ops if op[0] == "gemm"]
            self.assertEqual([op[1] for op in gemms], [n] * (4 * LAYERS - 3) + [rows] * 3)
            self.assertEqual(gemms[-3][3][0].value, e.ctx.value + (n - rows) * Q * 2)
            self.assertEqual(gemms[-2][3][0].value, e.u.value)
            self.assertEqual(gemms[-1][3][0].value, e.ff.value)
            self.assertEqual([op[1] for op in ops if op[0] == "sdpa"], [n] * LAYERS)
            norms = [op for op in ops if op[0] == "residual_norm"]
            self.assertEqual([op[1] for op in norms], [n] * (2 * LAYERS - 1) + [rows] * 2)
            for op in norms[-2:]:
                self.assertEqual(op[3][1].value, e.res.value + (n - rows) * D * 4)
            self.assertEqual(norms[-1][3][7], 1)
            self.assertEqual(norms[-1][3][2].value, e.u.value)
            activation = [op for op in ops if op[0] == "activate"][-1]
            self.assertEqual(activation[1], rows * FF // 256)
            self.assertEqual(activation[3][-1], rows)
            self.assertEqual(ops[-3][3][2].value, e.u.value)
        prefill24.release(e)

    def test_restore_on_failure(self):
        def broken(route, n, step):
            return [self.e.gpu.launch("kv_pairs", n, 256, P(64), P(80), P(96), n)]

        self.e.operations = broken
        with self.assertRaisesRegex(ValueError, "Missing"):
            with prefill24.install(self.e, tail=False):
                self.e.operations(self.r, 512, False)
        self.assertIs(self.e.gpu, self.g)
        self.assertIs(self.e.operations, broken)
        prefill24.release(self.e)


if __name__ == "__main__":
    unittest.main()
