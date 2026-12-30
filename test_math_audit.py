"""Synthetic scoring and tampering tests. No tokenizer, GPU or model needed."""

import ast
from pathlib import Path
import unittest

import challenges
from math_audit import PROMPTS, REVISIONS, summarize
from math_bench import MODES, prompts, prompt_hash, totals


def sample(text, eos=True):
    ids = [12, 151645] if eos else [12] * 48
    trace = [[4, 1, 0] for _ in range(len(ids) - 1)]
    if not eos:
        trace[-2:] = [[2, 1, 0], [1, 1, 0]]
    return dict(
        text=text,
        prefix=[151644, 1, 2, 3],
        ids=ids,
        eos=eos,
        prefill_us=3.0,
        decode_us=4.0,
        wall_us=7.1,
        trace=trace,
    )


def fixture():
    rows = {
        q["id"]: {m: sample("unknown") for m in MODES}
        for q in challenges.cases()
        if q["category"] == "Math"
    }
    return dict(
        model="0.6B",
        revision=REVISIONS["0.6B"],
        device="fixture",
        bits=12,
        capacity=512,
        limit=48,
        method="adaptive",
        prompts_sha256=PROMPTS,
        rows=rows,
        totals=totals(rows),
    )


class MathAuditTests(unittest.TestCase):
    def test_frozen_prompts(self):
        source = Path(__file__).with_name("instruction.py").read_text(encoding="utf-8")
        demo = next(
            ast.literal_eval(n.value)
            for n in ast.parse(source).body
            if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) == "DEMO"
        )
        chats = list(prompts(demo))
        self.assertEqual(len(chats), 192)
        self.assertEqual(prompt_hash(chats), PROMPTS)

    def test_matched_scoring(self):
        raw = fixture()
        questions = [q for q in challenges.cases() if q["category"] == "Math"]
        a, b, c = questions[:3]
        rows = raw["rows"]
        rows[a["id"]]["plain"] = sample(" " + a["expected"] + "\n", False)
        rows[a["id"]]["assisted"] = sample(a["expected"], False)
        rows[b["id"]]["assisted"] = sample(b["expected"] + "+0")
        rows[b["id"]]["examples"] = sample("0" + b["expected"])
        rows[c["id"]]["assisted"] = sample(c["expected"])
        rows[c["id"]]["plain"] = sample(c["expected"])
        rows[c["id"]]["examples"] = sample(c["expected"])
        raw["totals"] = totals(rows)
        report = summarize(raw)
        self.assertEqual(
            [report[k] for k in ("plain", "examples", "assisted", "invalid", "gained", "lost")],
            [2, 1, 2, 62, 1, 1],
        )
        self.assertEqual(report["totals"]["assisted"]["no_eos"], 1)

    def test_reject_inconsistent_evidence(self):
        mutations = [
            lambda r: r.update(revision="wrong"),
            lambda r: r.update(prompts_sha256="wrong"),
            lambda r: r["rows"].pop("M-01"),
            lambda r: r["rows"]["M-01"].pop("examples"),
            lambda r: r["totals"]["plain"].update(requests=63),
        ]
        for change in mutations:
            raw = fixture()
            change(raw)
            with self.assertRaises(ValueError):
                summarize(raw)

    def test_reject_invalid_sample(self):
        for field, value in (
            ("ids", [151645, 151645]),
            ("ids", [False, 151645]),
            ("ids", [1, 2]),
            ("prefix", [151644] * 465),
            ("trace", []),
            ("trace", [[4, 1, 25]]),
            ("trace", [[8, 1, 0]]),
            ("wall_us", 6.0),
            ("decode_us", float("nan")),
            ("text", 7),
            ("eos", False),
        ):
            raw = fixture()
            raw["rows"]["M-01"]["plain"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                summarize(raw)


if __name__ == "__main__":
    unittest.main()
