"""Synthetic scoring tests and prompt freeze checks. CPU standard library only."""

import unittest
from unittest.mock import patch

import holdout22
from arith22 import MODES, prompts, prompt_hash, totals
from score22 import PROMPTS, REVISIONS, summarize
from test_math_audit import sample


class ScoreTests(unittest.TestCase):
    def setUp(self):
        cases = [dict(q, expected="9") for q in holdout22.cases() if q["category"] == "Math"]
        mock = patch.object(holdout22, "cases", return_value=cases)
        mock.start()
        self.addCleanup(mock.stop)
        self.rows = {q["id"]: {m: sample("unknown") for m in MODES} for q in cases}
        self.raw = dict(
            model="0.6B",
            revision=REVISIONS["0.6B"],
            device="fixture",
            capacity=512,
            bits=12,
            limit=48,
            method="adaptive",
            prompts_sha256=PROMPTS,
            rows=self.rows,
            totals=totals(self.rows),
        )

    def test_prompts_independent_of_keys(self):
        chats = list(prompts())
        self.assertEqual(len(chats), 128)
        self.assertEqual(prompt_hash(chats), PROMPTS)
        for previous, assisted in zip(chats[::2], chats[1::2]):
            self.assertEqual(previous[0], assisted[0])
            self.assertEqual((previous[1], assisted[1]), MODES)
            self.assertEqual(previous[2][-1], assisted[2][-1])

    def test_termination_and_ablation(self):
        a, b, c, d, e = list(self.rows.values())[:5]
        a.update(previous=sample("3*3"), assisted=sample("8"))
        b.update(previous=sample("4.5*2"), assisted=sample("3 × 3 = 9"))
        c.update(previous=sample("9", False), assisted=sample("9", False))
        d.update(previous=sample("8"), assisted=sample("9"))
        e.update(previous=sample("3*3=9"), assisted=sample("3*3=8"))
        self.raw["totals"] = totals(self.rows)
        summary = summarize(self.raw)
        self.assertEqual(
            [
                summary[k]
                for k in (
                    "previous",
                    "parser_only",
                    "assisted",
                    "previous_invalid",
                    "invalid",
                    "gained",
                    "lost",
                )
            ],
            [1, 3, 2, 62, 61, 2, 1],
        )
        for route in MODES:
            self.assertEqual(summary["totals"][route]["no_eos"], 1)
            self.assertEqual(summary["totals"][route]["wall_us"], 454.4)

    def test_reject_changes(self):
        first = next(iter(self.rows.values()))
        for parent, key, wrong in (
            (self.raw, "method", "scalar"),
            (self.raw, "prompts_sha256", "changed"),
            (self.raw, "revision", "other"),
            (self.raw, "bits", 4),
            (self.raw, "rows", {}),
            (first, "assisted", {}),
            (first["previous"], "trace", [[8, 1, 0]]),
            (first["assisted"], "eos", False),
            (first["assisted"], "ids", [151645, 151645]),
            (self.raw["totals"]["previous"], "wall_us", 3.0),
        ):
            with self.subTest(field=key), patch.dict(parent, {key: wrong}):
                with self.assertRaises(ValueError):
                    summarize(self.raw)


if __name__ == "__main__":
    unittest.main()
