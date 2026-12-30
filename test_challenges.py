"""Independent calculations and freeze checks for the 2.1 challenge set."""
from collections import Counter
from fractions import Fraction as F
import hashlib
import json
from math import ceil, comb, gcd
from statistics import median, mode
import unittest

import challenges
import workloads


class TestChallenges(unittest.TestCase):
    def test_answers(self):
        # Reconstruct each answer directly from the story, using exact rationals.
        derived = [
            38-12+1, 43-29, 64+17, 46-F(46, 2), 19-19, len(range(84, 121)), 28-6+9, 16+20+16,
            F(175, 5), F(50-26, 2), 9+7*8, 505-3*55, 6*10-42, 75-21-6, 94//9, F(24*9, 6),
            60+20-25-10, 75-35-25, 20+60+15, len(range(0, 31, 5)), 40-27, 60+42-17, 2*11, (50-38)//3,
            F(30*80, 100), 75*F(120, 100), F(60*100, 40), F(14*100, 40), F(12*100, 200),
            95-40, 60*(1-F(3, 4)), 30*(1-F(2, 5)-F(1, 3)),
            F(126, 7), ceil(F(20+3, 4)), 47%6, F(72, 6)-1, F(56*3, 3+5), F(24*4, 3),
            F(108, 4+8), gcd(36, 48),
            12*9-12, F(56, 4), F(15*8, 2), 2*3*4, len(range(0, 46, 3)), 3*90, 2000-750, 2000-1650,
            15*3-11-16, median([8, 12, 14, 18]), mode([6, 8, 4, 6, 5, 6]), 12-(-7),
            comb(5, 2), 3*2*2, sum(2**i for i in range(5)), 12+8*3,
            20*(3+F(30, 60)), F(64, 4), F(100-60, 9-4), 7*(8-2), F(80, 3+1), (22-9)*2,
            9*8, 3*(26-2*11),
        ]
        rows = [r for r in challenges.cases() if r["category"] == "Math"]
        self.assertEqual(len(derived), 64)
        for row, answer in zip(rows, derived, strict=True):
            with self.subTest(case=row["id"]):
                self.assertEqual(answer, int(answer))
                self.assertGreaterEqual(answer, 0)
                self.assertEqual(row["expected"], str(int(answer)))
                self.assertTrue(row["prompt"].endswith(" Reply with the integer alone."))

    def test_population(self):
        rows = challenges.cases()
        self.assertEqual(Counter(r["category"] for r in rows), dict(Math=64, Coding=32, Conversation=32))
        self.assertEqual(len({r["id"] for r in rows}), 128)
        def normalized(r):
            return " ".join(r["prompt"].lower().split())
        old = workloads.cases() + workloads.transfer() + workloads.instruction_cases()
        prompts = set(map(normalized, rows))
        self.assertEqual(len(prompts), 128)
        self.assertTrue(prompts.isdisjoint(map(normalized, old)))
        for r in rows:
            self.assertEqual(set(r), {"id", "category", "prompt", "expected"})
            self.assertNotIn("<|", r["prompt"])
            self.assertLess(len(r["prompt"].split()), 55)
            if r["category"] != "Math":
                self.assertIsNone(r["expected"])

    def test_freeze(self):
        payload = json.dumps(challenges.cases(), sort_keys=True).encode()
        self.assertEqual(hashlib.sha256(payload).hexdigest(),
                         "499dfb2c707ad9d18e44ffbc2ee17488d1dc9d9b8eeeaec1589453bb2a6b528c")
