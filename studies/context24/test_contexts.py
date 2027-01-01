"""Run from the repository root with unittest discover -s studies/context24 -p test_contexts.py."""

from collections import Counter
import os
import unittest

if __package__:
    from . import contexts
else:
    import contexts


class FrozenInputs(unittest.TestCase):
    def test_design(self):
        bank = contexts.load_corpus()
        self.assertEqual(len(bank), 16)
        self.assertEqual(len({case["family"] for case in bank}), 16)
        self.assertEqual(
            Counter(case["category"] for case in bank),
            dict(technical=4, reasoning=4, operations=4, writing=4),
        )
        records = [r for case in bank for r in case["records"]]
        self.assertEqual(len(records), 902)
        self.assertEqual(len(set(records)), len(records))
        for r in records:
            self.assertTrue(r.endswith(".") and r == r.strip() and "\n" not in r)

    def test_nested_records(self):
        rows = list(contexts.prompts())
        self.assertEqual(len(rows), 64)
        self.assertEqual(len({row["id"] for row in rows}), 64)
        self.assertEqual(len({row["prompt"] for row in rows}), 64)
        for case in contexts.load_corpus():
            group = [r for r in rows if r["family"] == case["family"]]
            self.assertEqual(tuple(r["target"] for r in group), (128, 512, 1024, 2048))
            previous = []
            for row in group:
                lines = row["prompt"].splitlines()
                self.assertEqual(lines[0], case["anchor"])
                self.assertEqual(lines[-2:], ["", case["task"]])
                self.assertNotIn("<|", row["prompt"])
                current = lines[1:-2]
                self.assertGreater(len(current), len(previous))
                self.assertEqual(previous, current[: len(previous)])
                previous = current
            self.assertEqual(previous, case["records"])

    @unittest.skipUnless(os.environ.get("X288_TOKENIZER_JSON"), "Set X288_TOKENIZER_JSON for Qwen3")
    def test_production_lengths(self):
        from tokenizers import Tokenizer
        from generate import chat_ids

        tokenizer = Tokenizer.from_file(os.environ["X288_TOKENIZER_JSON"])
        rows = contexts.build(tokenizer)
        self.assertEqual(
            Counter(len(row["prefix"]) for row in rows), {128: 16, 512: 16, 1024: 16, 2048: 16}
        )
        for row in rows:
            self.assertEqual(row["prefix"], chat_ids(tokenizer, row["prompt"]))
            self.assertEqual(len(row["prefix"]), row["target"])
            self.assertTrue(all(isinstance(token, int) for token in row["prefix"]))
        with self.assertRaisesRegex(ValueError, "formatted to"):
            contexts.build(
                Tokenizer.from_str(
                    '{"model":{"type":"WordLevel","vocab":{"[UNK]":0},"unk_token":"[UNK]"}}'
                )
            )


if __name__ == "__main__":
    unittest.main()
