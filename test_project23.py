"""Offline checks for project23. GPU compilation and numerical parity are separate."""

from pathlib import Path
import random
import re
from struct import Struct
import unittest


SOURCE = Path(__file__).with_name("project23.cu").read_text(encoding="utf-8")
F16, F32, U16 = Struct("<e"), Struct("<f"), Struct("<H")


def half(bits):
    return F16.unpack(U16.pack(bits))[0]


def f32(value):
    return F32.unpack(F32.pack(value))[0]


def signed(code):
    return code - 16 if code >= 8 else code


def decode(word):
    # Model the low and high halves of each packed PTX subtraction.
    pairs = []
    for shift in (0, 4, 8, 12):
        bits = ((word >> shift) & 0x000F000F) ^ 0x64086408
        pairs.append((half(bits & 65535) - 1032, half(bits >> 16) - 1032))
    return [pair[side] for side in (0, 1) for pair in pairs]


def dot(x, w):
    # The product of a finite binary16 value and a signed nibble fits binary32.
    s = x[0] * w[0]
    for i in range(1, 4):
        s = f32(s + x[i] * w[i])
    return s


def reduce_warp(sums):
    for gap in (16, 8, 4, 2, 1):
        sums = [f32(value + sums[lane ^ gap]) for lane, value in enumerate(sums)]
    return F32.pack(sums[0])


def original(weights, scales, x, row, k):
    sums = [0.0] * 32
    for lane in range(32):
        for col in range(2 * lane, k // 4, 64):
            base = row * (k // 4) + col
            subtotal = 0.0
            for offset in range(2):
                block = U16.unpack_from(weights, 2 * (base + offset))[0]
                w = [signed((block >> shift) & 15) for shift in (0, 4, 8, 12)]
                start = 4 * (col + offset)
                subtotal = f32(subtotal + dot(x[start : start + 4], w))
            sums[lane] = f32(sums[lane] + subtotal * scales[base // 8])
    return reduce_warp(sums)


def projected(weights, scales, x, row, k):
    sums = [0.0] * 32
    for col in range(k // 8):
        lane = col % 32
        base = row * (k // 8) + col
        word = int.from_bytes(weights[base * 4 : base * 4 + 4], "little")
        codes = decode(word)
        values = x[8 * col : 8 * col + 8]
        subtotal = f32(dot(values[:4], codes[:4]) + dot(values[4:], codes[4:]))
        sums[lane] = f32(sums[lane] + subtotal * scales[base // 4])
    return reduce_warp(sums)


class ProjectionTests(unittest.TestCase):
    def test_packed_half_pairs(self):
        for i in range(4):
            for low in range(16):
                for high in range(16):
                    word = 0xFFFFFFFF ^ (((15 ^ low) | ((15 ^ high) << 16)) << (4 * i))
                    expected = [-1] * 8
                    expected[i], expected[i + 4] = signed(low), signed(high)
                    self.assertEqual(decode(word), expected)
        self.assertEqual(F16.pack(decode(0)[0]), b"\x00\x00")

    def test_eight_b_projection_widths(self):
        rng = random.Random(2317)
        for k in (4096, 12288):
            weights = rng.randbytes(2 * k // 2)
            scales = [half(rng.randrange(1, 0x3800)) for _ in range(2 * k // 32)]
            for j in range(8):
                x = [half(rng.randrange(0x4400) | (rng.randrange(2) << 15)) for _ in range(k)]
                row = j % 2
                with self.subTest(k=k, position=j):
                    self.assertEqual(
                        projected(weights, scales, x, row, k), original(weights, scales, x, row, k)
                    )

    def test_lane_coverage_and_scales(self):
        for k in (1024, 2048, 2560, 3072, 4096, 6144, 9728, 12288):
            stride = k // 8
            for row in (0, 1, 24575):
                for col in range(stride):
                    base = row * stride + col
                    self.assertEqual(base // 4, (row * k + col * 8) // 32)
                    self.assertEqual(base // 4, (row * k + col * 8 + 7) // 32)
            for width in (2, 4, 8):
                indices = [
                    j * stride + col
                    for j in range(width)
                    for lane in range(32)
                    for col in range(lane, stride, 32)
                ]
                self.assertEqual(sorted(indices), list(range(width * stride)))

    def test_source_contract(self):
        self.assertEqual(re.findall(r"^ALIGNED23\((\d+)\)", SOURCE, re.M), ["2", "4", "8"])
        compact = "".join(SOURCE.replace(chr(92), "").split())
        for snippet in (
            "aligned_##B##_4(constvoid*w,constu16*h,constuint2*x,void*y,intm,intk,intf)",
            "(word&0x000f000fu)^0x64086408u",
            "sub.rn.f16x2",
            "gain=f16(scales[base/4])",
            "constuint4v=x[j*stride+col]",
            "sum[j]+=subtotal*gain",
            "warp_sum(sum[j])",
            "((float*)y)[j*m+row]=s",
            "((u16*)y)[j*m+row]=bits16(s)",
        ):
            self.assertIn(snippet, compact)
        self.assertNotIn("__syncthreads", SOURCE)


if __name__ == "__main__":
    unittest.main()
