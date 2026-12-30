"""Offline regressions for measurement boundaries, prior contents and recorded controls."""

import copy
from collections import Counter
import unittest

from audit import read
from audit22 import check_integrated, logits, summarize_windows
from campaign22 import schedule, study


class CampaignTests(unittest.TestCase):
    def test_schedule(self):
        for size, count in (("0.6B", 128), ("1.7B", 48), ("4B", 48)):
            questions, arms = study(size)
            items = list(schedule(size))
            self.assertEqual(len(items), len(arms) ** 2)
            self.assertEqual(len(questions), count)
            for i in range(len(arms)):
                block = items[i * len(arms) : (i + 1) * len(arms)]
                self.assertEqual({name for _, name, _ in block}, set(arms))
                self.assertEqual({tuple(keys) for _, _, keys in block}, {tuple(block[0][2])})
                self.assertEqual(set(block[0][2]), {r["id"] for r in questions})
                self.assertEqual({r[1] for r in items[i :: len(arms)]}, set(arms))
            if count == 48:
                self.assertEqual(list(Counter(q["category"] for q in questions).values()), [16] * 3)
        with self.assertRaises(ValueError):
            study("8B")

    def test_counter_and_trial_mutations(self):
        # A tiny valid EOS-terminated replay. No accelerator, timers or estimator required.
        from unittest.mock import patch

        methods = ("v1", "vector")
        trial = dict(ids=[12, 151645], trace=[[4, 1, 0]], wall_us=4, prefill_us=2, decode_us=1)
        plan = [(0, m, ["x"]) for m in methods]
        source = [
            dict(
                round=0,
                method=m,
                order=["x"],
                responses=[copy.deepcopy(trial)],
                start_mj=10 + i * 20,
                end_mj=30 + i * 20,
                wall_ns=5000,
                temperatures_c=[60, 61],
            )
            for i, m in enumerate(methods)
        ]

        def summarize(w):
            with patch("audit22.compare", return_value={}):
                return summarize_windows(w, plan, {"x": [1, 2, 3]}, {"x": trial["ids"]}, 48)[0]

        self.assertEqual(summarize(source)["methods"]["v1"]["jpt"], 0.01)
        for mutation in (
            lambda w: w.update(start_mj=29),
            lambda w: w.update(end_mj=30),
            lambda w: w.update(wall_ns=3998),
            lambda w: w.update(order=["y"]),
            lambda w: w.update(method="width"),
            lambda w: w.update(temperatures_c=[]),
            lambda w: w["responses"].clear(),
            lambda w: w["responses"][0].update(decode_us=float("nan")),
            lambda w: w["responses"][0]["ids"].__setitem__(0, 13),
            lambda w: w["responses"][0]["trace"][0].__setitem__(2, 3),
        ):
            rows = copy.deepcopy(source)
            mutation(rows[-1])
            with self.subTest(line=mutation.__code__.co_firstlineno), self.assertRaises(ValueError):
                summarize(rows)

    def test_output_hash(self):
        row = [dict(width=n, base="a" * 64, vector="a" * 64) for n in (2, 4, 8)]
        logits(row)
        row[1]["base"] = "b" * 64
        with self.assertRaises(ValueError):
            logits(row)

    def test_composed_math(self):
        raw = read("results/vector22-0.6B.json")
        reference = read("results/arith22-0.6B.json")
        self.assertEqual(check_integrated(raw, reference), 64)
        sample = next(iter(raw["rows"].values()))
        sample["ids"][0] = -1
        with self.assertRaises(ValueError):
            check_integrated(raw, reference)


if __name__ == "__main__":
    unittest.main()
