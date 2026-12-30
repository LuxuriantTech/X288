"""Offline checks for the 2.2 evaluation freeze."""

from collections import Counter
from fractions import Fraction as F
import hashlib
import json
from math import ceil, comb, lcm
import unittest

import challenges
import holdout22
import workloads


class TestHoldout22(unittest.TestCase):
    def test_math_keys(self):
        # Separate derivations from the facts in each question, in ID order.
        answers = [
            48-9-5, 27+27+17, 15+24-1, 2*14-28, 95-4*19, F(58-6, 2), 18+31-6, F(41-11, 2),
            48+3*8, 9*4-11, F(128-12*4, 5), F(450, 10), F(95-39, 7), 4*20-13-3, 54*(7-2), F(100-31, 3),
            60+12-(42-5), 50+40-60, 120+30-3*5, 24-20+5, 2*6*7, 2*(150//50), 30/F(3, 2), 4*6+3*4,
            180*(1-F(85, 100)), 92-80, 100/F(40, 100), F((15-12)*100, 12), 100*F(120, 100)-8,
            54*(1-F(1, 3))*F(1, 2), 32*F(7, 8), F(12*100, 12+28),
            F(98, 7), ceil(F(73, 20)), 67%12, F(30*7, 5), min(24//3, 16//2), F(1050, 70), F(48*8, 4),
            min(10//2, 14//4),
            2*(F(84, 7)+7), 5*5, F(600, 25), 6**3, 180-45-70, F(360, 8), 1000*F(3, 8), 100+80-8,
            4*21-17-18-25, F(9+11+13, 3), 25-max(18, 16), -7-(-23), comb(8, 2), 5*4, 3**4, 3*18,
            (4+6)*4, F(30*2, 5), F(144, 5+3), next(h for h in range(11) if 5*h-2*(10-h) == 29),
            6*(6-2), F(18+8, 2), 40*F(4, 5), lcm(8, 12),
        ]
        rows = [r for r in holdout22.cases() if r["category"] == "Math"]
        for row, answer in zip(rows, answers, strict=True):
            with self.subTest(case=row["id"]):
                self.assertEqual(answer, int(answer))
                self.assertGreaterEqual(answer, 0)
                self.assertEqual(row["expected"], str(int(answer)))
                self.assertTrue(row["prompt"].endswith(" Reply with the integer alone."))

    def test_population(self):
        rows = holdout22.cases()
        old = workloads.cases() + workloads.transfer() + workloads.instruction_cases() + challenges.cases()
        self.assertEqual(len(old), 528)
        self.assertEqual(Counter(r["category"] for r in rows), dict(Math=64, Coding=32, Conversation=32))
        self.assertEqual(len({r["id"] for r in rows}), 128)
        self.assertTrue({r["id"] for r in rows}.isdisjoint(r["id"] for r in old))

        def normalized(batch):
            return {" ".join(r["prompt"].casefold().split()) for r in batch}

        self.assertEqual(len(normalized(rows)), 128)
        self.assertTrue(normalized(rows).isdisjoint(normalized(old)))
        for r in rows:
            self.assertEqual(set(r), {"id", "category", "prompt", "expected"})
            self.assertNotIn("<|", r["prompt"])
            self.assertTrue(0 < len(r["prompt"].split()) < 55)
            if r["category"] != "Math":
                self.assertIsNone(r["expected"])

    def test_digest(self):
        payload = json.dumps(holdout22.cases(), sort_keys=True).encode()
        self.assertEqual(hashlib.sha256(payload).hexdigest(),
                         "0a9c1a196dd0a4f96782740cb399e4e631fa0b8e34e8e56fc1f4dee420d1fa40")
