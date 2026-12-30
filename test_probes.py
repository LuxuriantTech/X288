"""Offline guards for follow-up evaluation and serving evidence."""

import unittest
from unittest.mock import patch
from collections import Counter
import audit
from workloads import cases, transfer, instruction_cases


class Probes(unittest.TestCase):
    def altered(self, name, change, check):
        d = audit.read(name)
        change(d)
        read = audit.read
        with patch.object(audit, "read", side_effect=lambda n: d if n == name else read(n)):
            with self.assertRaises((ValueError, TypeError)):
                check()

    def test_population(self):
        main = cases()
        self.assertEqual(
            Counter(q["category"] for q in main), Counter(Coding=80, Math=80, Conversation=80)
        )
        self.assertEqual(sum(r["expected"] is not None for r in main), 140)
        rows = main + transfer() + instruction_cases()
        self.assertEqual(len({r["prompt"] for r in rows}), 400)
        self.assertEqual(len({r["id"] for r in rows}), 400)

    def test_truncated_grammar(self):
        self.altered(
            "results/transfer-0.6B.json",
            lambda d: next(iter(d["rows"].values()))["raw"].clear(),
            audit.followups,
        )

    def test_extra_text(self):
        self.altered(
            "results/transfer-1.7B.json",
            lambda d: next(iter(d["rows"].values())).update(text="ten"),
            audit.followups,
        )

    def test_instruction_pair(self):
        def corrupt(d):
            pair = next(iter(d["rows"].values()))
            pair["examples"]["prefix"] = pair["plain"]["prefix"]

        self.altered("results/instruction-4B.json", corrupt, audit.followups)

    def test_excess_usage(self):
        self.altered(
            "results/http.json",
            lambda data: data["0.6B"]["calls"][1]["usage"].update(total_tokens=8765),
            audit.api_checks,
        )

    def test_llama_cache(self):
        self.altered(
            "peers/llama.json",
            lambda d: next(iter(d["trials"][0].values()))["server"].update(cache_n=1),
            lambda: audit.peers(audit.read("holdout/records.json")),
        )

    def test_fixed_order(self):
        self.altered(
            "results/0.6B-w12.json",
            lambda d: d["order"][0].reverse(),
            lambda: audit.scale(
                audit.read("holdout/inputs.json"), audit.read("holdout/records.json")
            ),
        )

    def test_current_scores(self):
        scores = audit.followups()
        self.assertEqual(scores["instruction"]["4B"], {"plain": 0, "examples": 36})
        self.assertEqual(audit.api_checks(), 12)


if __name__ == "__main__":
    unittest.main()
