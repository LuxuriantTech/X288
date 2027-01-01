"""Reproduce the R7 fixtures and check arithmetic, causality and data layout."""

import hashlib
import json
import struct
import unittest
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path

if __package__:
    from . import block as b
else:
    import block as b


FIXTURE = Path(__file__).with_name("digests.json")
SIZES = dict(x=256, wq=1024, wk=1024, wv=1024, wo=1024, w1=2048, w2=2048)
STAGES = "n1 q k v scores prob ctx proj r1 n2 up act down y".split()


def digest(values):
    return hashlib.sha256(struct.pack(f"<{len(values)}h", *values)).hexdigest()


def fingerprints(data, stages):
    return {key: {k: digest(v) for k, v in tensors.items()}
            for key, tensors in (("inputs", data), ("stages", stages))}


def nearest(value):
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


class Arithmetic(unittest.TestCase):
    def test_exp_table(self):
        with localcontext() as ctx:
            ctx.prec = 70
            expected = tuple(nearest(32767 * (-Decimal(i) / 16).exp()) for i in range(193))
        self.assertEqual(b.EXP, expected)
        self.assertEqual(b.softmax([-193, -192, -999, 0]), [0, 0, 0, 127])
        self.assertEqual(b.softmax([0, 0]), [64, 64])

    def test_signed_rounding(self):
        for d in (1, 2, 16, 32, 127, 181, 65534):
            for q in (0, 1, 2, 126, 127):
                for delta in (-1, 0, 1):
                    for sign in (-1, 1):
                        n = sign * (q * d + d // 2 + delta)
                        self.assertEqual(b.rdiv(n, d), nearest(Decimal(n) / d))
        for d in (0, -1):
            with self.assertRaises(ValueError):
                b.rdiv(1, d)

    def test_normalization(self):
        # Sum of squares = 131040. RMS with epsilon is exactly 64.
        ties = [1, -1, 63, -63] + [127] * 7 + [1, 0, 100, 14] + [0] * 17
        self.assertEqual(b.rmsnorm(ties)[:4], [1, -1, 32, -32])
        rows = [ties, [0] * 32, [127] + [0] * 31, [-127] + [0] * 31]
        for seed in b.SEEDS:
            x = b.inputs(seed)["x"]
            rows.extend(x[i:i + 32] for i in range(0, 256, 32))
        with localcontext() as ctx:
            ctx.prec = 70
            for row in rows:
                root = (Decimal(sum(a * a for a in row)) / 32 + 1).sqrt()
                expected = [max(-127, min(127, nearest(32 * a / root))) for a in row]
                self.assertEqual(b.rmsnorm(row), expected)

    def test_weight_order(self):
        self.assertEqual(b.linear([3, -4, 5, 6], [1, 0, 0, 1, 2, -3], 2, 1),
                         [3, -4, 18, 5, 6, -8])

    def test_saturation(self):
        for sign in (-1, 1):
            data = {k: [4] * n for k, n in SIZES.items()}
            data["x"] = [sign * 32] * 256
            data["wk"] = [-4] * 1024
            data["w1"] = data["w2"] = [sign * 4] * 2048
            s = b.forward(data)
            for key in ("q", "v", "proj", "r1", "down", "y"):
                self.assertEqual(s[key], [sign * 127] * 256, key)
            self.assertEqual(s["k"], [-sign * 127] * 256)
            self.assertEqual(s["scores"], [-713] * 256)
            self.assertEqual(s["up"], [127] * 512)
            self.assertEqual(s["act"], s["up"])
            # At token 1 independent rounding produces 64 + 64, so ctx clips.
            self.assertEqual(s["ctx"][32:64], [sign * 127] * 32)
            # At token 5 the six probabilities total 126, without correction.
            self.assertEqual(s["ctx"][160:192], [sign * 126] * 32)


class Block(unittest.TestCase):
    def test_fixtures(self):
        reference = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(b.SEEDS, (288, 1207, 4711))
        self.assertEqual(list(reference), ["288", "1207", "4711"])
        for seed in b.SEEDS:
            data = b.inputs(seed)
            self.assertEqual({k: len(v) for k, v in data.items()}, SIZES)
            for k, values in data.items():
                self.assertLessEqual(max(map(abs, values)), 32 if k == "x" else 4)
            s = b.forward(data)
            self.assertEqual(data, b.inputs(seed))
            self.assertEqual(list(s), STAGES)
            for k, values in s.items():
                self.assertEqual(len(values), 512 if k in ("up", "act") else 256)
                self.assertLessEqual(max(map(abs, values)), 713 if k == "scores" else 127)
            self.assertEqual(s["act"], [max(0, a) for a in s["up"]])
            self.assertEqual(fingerprints(data, s), reference[str(seed)])

    def test_zero_and_mask(self):
        s = b.forward({k: [0] * n for k, n in SIZES.items()})
        for k, values in s.items():
            if k != "prob":
                self.assertFalse(any(values), k)
        for t, p in enumerate((127, 64, 42, 32, 25, 21, 18, 16)):
            row = [p] * (t + 1) + [0] * (7 - t)
            self.assertEqual(s["prob"][32 * t:32 * (t + 1)], row * 4)

    def test_future_peak(self):
        # A future key wins the raw score by 1426. It must not set the row max.
        q = [127] * 256
        k = [-127] * 32 + [127] * 224
        v = list(range(32)) + [-127] * 224
        scores, prob, ctx = b.attention(q, k, v)
        self.assertEqual(scores[:32], ([-713] + [713] * 7) * 4)
        self.assertEqual(prob[:32], ([127] + [0] * 7) * 4)
        self.assertEqual(ctx[:32], v[:32])

    def test_all_prefixes(self):
        for seed in b.SEEDS:
            original = b.inputs(seed)
            base = b.forward(original)
            for end in range(1, 8):
                n = end * 32
                x = original["x"]
                changed = x[:n] + [32 if a <= 0 else -32 for a in x[n:]]
                alt = b.forward(dict(original, x=changed))
                self.assertNotEqual(base["y"][n:], alt["y"][n:])
                self.assertNotEqual(base["scores"][:n], alt["scores"][:n])
                for k in STAGES:
                    if k == "scores":
                        for t in range(end):
                            for h in range(4):
                                i = 32 * t + h * 8
                                self.assertEqual(base[k][i:i + t + 1], alt[k][i:i + t + 1])
                    else:
                        stop = end * (64 if k in ("up", "act") else 32)
                        self.assertEqual(base[k][:stop], alt[k][:stop], (seed, end, k))

    def test_invalid_inputs(self):
        for key in SIZES:
            data = b.inputs(288)
            for invalid in (-128, 128, True, 0.0):
                data[key][0] = invalid
                with self.assertRaises(ValueError):
                    b.forward(data)
            data[key] = data[key][1:]
            with self.assertRaises(ValueError):
                b.forward(data)
            del data[key]
            with self.assertRaises(KeyError):
                b.forward(data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
