"""Crossover design, archival replay and corruption checks, without a GPU."""

from collections import Counter
import copy
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import verify24 as v
else:
    import verify24 as v


class Balance(unittest.TestCase):
    def test_every_family_switches_order(self):
        cases = v.read("inputs.json")["cases"]
        counts, first, order_by_round = Counter(), Counter(), Counter()
        for r, group, order in v.paired24.schedule(cases):
            self.assertEqual(len(order), 16)
            for (key, a), (other, b) in zip(order[::2], order[1::2]):
                self.assertEqual(key, other)
                self.assertEqual({a, b}, set(v.a.ARMS))
                counts[key] += 1
                first[key, a] += 1
                order_by_round[r, key.rsplit("-", 1)[1], a] += 1
        self.assertEqual((len(counts), set(counts.values())), (32, {2}))
        self.assertEqual((len(first), set(first.values())), (64, {1}))
        self.assertEqual((len(order_by_round), set(order_by_round.values())), (8, {8}))

    def test_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as out:
            (Path(out) / "trial.json").write_text('{"n":1,"n":2}', encoding="ascii")
            with self.assertRaisesRegex(ValueError, "Duplicate JSON key"):
                v.read("trial.json", Path(out))


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.primary = v.read("inference.json")
        cls.source = v.read("source.json")
        cls.paired = v.read("paired.json")

    def test_changed_source(self):
        data = copy.deepcopy(self.source)
        data["cases"][0]["prompt"] += "."
        with self.assertRaisesRegex(ValueError, "Frozen source input"):
            v.verify_source(data, self.primary)

    def test_source_overlaps_primary(self):
        data = copy.deepcopy(self.source)
        data["windows"][0]["start_mj"] = self.primary["windows"][-1]["end_mj"] - 1
        with self.assertRaisesRegex(ValueError, "Energy or clock"):
            v.verify_source(data, self.primary)

    def test_crossover_corruption(self):
        for kind in ("runtime", "clock", "output", "order", "monitor"):
            data = copy.deepcopy(self.paired)
            row = data["windows"][0]
            if kind == "runtime":
                data["capacity"] += 1
            if kind == "output":
                row["responses"][0]["ids"][0] += 1
            if kind == "order":
                row["order"].reverse()
            if kind == "clock":
                row["wall_ns"] = 1
            if kind == "monitor":
                row["game_end"] = 1
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                v.paired24.verify(data, self.primary, self.source["windows"][-1]["end_mj"])

    def test_training_tampering(self):
        raw = v.read("train.json")
        raw["pairs"][1]["runs"][0]["changed"] -= 1
        with self.assertRaisesRegex(ValueError, "parameter coverage"):
            v.training_summary(raw)

    def test_summary_drift(self):
        data = v.read("summary.json")
        data["inference"]["lengths"]["2048"]["delta"]["decode_pct"] += 1
        with self.assertRaisesRegex(ValueError, "Stale summary"):
            v.verify_files(v.RESULTS, data)


if __name__ == "__main__":
    unittest.main()
