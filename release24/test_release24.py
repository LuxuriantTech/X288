"""Detect corruption of the published v2.4.0 measurements without a GPU."""

from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit240 as audit


def data(name):
    return audit.read(audit.RESULTS / (name + ".json"))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.primary = data("inference")

    def test_overlapping_campaigns(self):
        cases = data("idle")
        cases["extended"] = dict(cases["training"], phase="extended")
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            audit.admission(cases)

    def test_incomplete_coverage(self):
        cases = data("idle")
        del cases["extended"]
        with self.assertRaisesRegex(ValueError, "Missing"):
            audit.admission(cases)

    def test_game_before_a_window(self):
        cases = data("prefix")
        cases["windows"][0]["game_start"] = True
        with self.assertRaisesRegex(ValueError, "Competing process"):
            audit.prefix_verify.verify(cases, self.primary)

    def test_reuse_requires_an_earlier_fill(self):
        cases = data("prefix")
        reuse = next(w for w in cases["windows"] if w["method"] == "reuse")
        reuse["responses"][0]["cache_hit"] = True
        with self.assertRaisesRegex(ValueError, "Incorrect reuse flag"):
            audit.prefix_verify.verify(cases, self.primary)

    def test_time_includes_the_lookup(self):
        cases = data("prefix")
        reuse = next(w for w in cases["windows"] if w["method"] == "reuse")
        reuse["responses"][1]["lookup_ns"] = 0
        with self.assertRaisesRegex(ValueError, "Lookup overhead"):
            audit.prefix_verify.verify(cases, self.primary)

    def test_changed_document_answer(self):
        cases = data("prefix")
        cases["windows"][0]["responses"][2]["ids"][0] += 1
        with self.assertRaisesRegex(ValueError, "Greedy mismatch"):
            audit.prefix_verify.verify(cases, self.primary)

    def test_counter_rollback(self):
        cases = data("prefix")
        window = cases["windows"][0]
        window["end_mj"] = window["start_mj"]
        with self.assertRaisesRegex(ValueError, "Document energy"):
            audit.prefix_verify.verify(cases, self.primary)

    def test_larger_arena_is_separate(self):
        record = data("long")
        record["capacity"] = self.primary["capacity"]
        with self.assertRaisesRegex(ValueError, "Long configuration"):
            audit.long24.verify(record, self.primary)

    def test_long_arms_are_counterbalanced(self):
        record = data("long")
        record["windows"][0]["method"] = record["windows"][1]["method"]
        with self.assertRaisesRegex(ValueError, "Long window order"):
            audit.long24.verify(record, self.primary)

    def test_long_answer_drift(self):
        record = data("long")
        record["windows"][-1]["responses"][2]["ids"][-1] += 1
        with self.assertRaisesRegex(ValueError, "Scalar mismatch"):
            audit.long24.verify(record, self.primary)

    def test_api_coverage(self):
        cases = data("api")
        self.assertEqual(audit.serve24.verify(cases, self.primary), 10)
        cases["replies"].pop()
        with self.assertRaises(ValueError):
            audit.serve24.verify(cases, self.primary)

    def test_api_usage_and_text(self):
        for field in ("usage", "text", "finish"):
            with self.subTest(field=field):
                cases = data("api")
                cases["replies"][-1][field] = "changed"
                with self.assertRaisesRegex(ValueError, "Incorrect long input"):
                    audit.serve24.verify(cases, self.primary)

    def test_dashboard_pairing(self):
        summary = data("summary")
        audit.presentation(summary, False)
        summary["prefix"]["hits"] -= 1
        with self.assertRaisesRegex(ValueError, "Summary drift"):
            audit.presentation(summary, False)


if __name__ == "__main__":
    unittest.main()
