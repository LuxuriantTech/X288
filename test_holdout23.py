"""Freeze checks and exact derivations for X288 2.3."""

from collections import Counter
from datetime import date
from fractions import Fraction as F
import hashlib
import json
from math import ceil, comb, lcm, perm
from statistics import median, mode
import unittest

import challenges
import holdout22
import holdout23
import workloads


class TestHoldout23(unittest.TestCase):
    def test_math_keys(self):
        # Recompute each story in order, independently of its stored key.
        answers = [
            86 - 25 - 14,
            21 + 12,
            47 + 8,
            45 - 9 * 3,
            72 - 39 - 6,
            24 - 4 * 6,
            19 - 7,
            145 - 117 + 1,
            20 - 2 - 4,
            F(27, 3) * 6,
            800 - 690,
            F(39 - 5, 2),
            180 - 43 - 12,
            22 * 4 - 52,
            800 // 85,
            3 * 12 + 20,
            60 + 37 - 47,
            60 - 31 - 15,
            60 + 40 - 5 - 15,
            12 + 3,
            (date(2025, 8, 3) - date(2025, 7, 28)).days,
            60 - 42,
            3 * 7,
            F(16 * 30, 60),
            F(90 * 60, 100),
            240 * (1 - F(10, 100)),
            F(35 * 100, 70),
            40 / F(25, 100),
            60 * F(110, 100),
            50 * F(90, 100) - 5,
            72 * (1 - F(1, 4) - F(1, 6)),
            40 * (1 - F(3, 5)),
            F(51, 3),
            ceil(F(56, 9)),
            100 % 16,
            48 * F(3, 8),
            F(49 + 7, 2),
            F(144, 6),
            3 * 16 - 8,
            min(21 // 3, 13 // 2),
            9 * 5 - 10,
            6 * 8,
            F(2 * 63, 7),
            next(s for s in range(1, 513) if s**3 == 512),
            180 - 50,
            5 * 2 * (20 + 10),
            1000 - 675,
            15 * 3,
            F(10 + 20 + 15 + 11, 4),
            median([19, 8, 24, 16, 12]),
            mode([8, 11, 9, 7, 9]),
            12 - (-5),
            comb(6, 2),
            perm(4, 3),
            sum(2**i for i in range(6)),
            sum(range(10, 14)),
            F(225 * 60, 300),
            F(48 * 80, 60),
            (900 - 600) // 25,
            3 + 12 - 7 + 2,
            F(36 + 6, 2),
            F(61 - 4, 3),
            next(2 * d for d in range(21) if 2 * d + 4 * (20 - d) == 70),
            lcm(9, 12),
        ]
        rows = [r for r in holdout23.cases() if r["category"] == "Math"]
        for row, answer in zip(rows, answers, strict=True):
            with self.subTest(case=row["id"]):
                self.assertEqual(answer, int(answer))
                self.assertGreaterEqual(answer, 0)
                self.assertEqual(row["expected"], str(int(answer)))
                self.assertTrue(row["prompt"].endswith(" Reply with the integer alone."))

    def test_population(self):
        rows = holdout23.cases()
        old = (
            workloads.cases()
            + workloads.transfer()
            + workloads.instruction_cases()
            + challenges.cases()
            + holdout22.cases()
        )
        self.assertEqual(len(old), 656)
        self.assertEqual(
            Counter(r["category"] for r in rows), dict(Math=64, Coding=32, Conversation=32)
        )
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
        payload = json.dumps(holdout23.cases(), sort_keys=True).encode()
        self.assertEqual(
            hashlib.sha256(payload).hexdigest(),
            "3539393be52b1ceb98b4858bcb53a1ebf9d9aa73a4933e69e332b8a48b3d41c2",
        )
