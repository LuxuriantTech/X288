"""Regression and corruption checks for the CPU-only v2.3 trace verifier."""

import json
from pathlib import Path
import unittest
from unittest.mock import patch

import trace22
from trace23 import verify

STOP = 151645


class TestTrace23(unittest.TestCase):
    def test_existing_traffic(self):
        archive = Path(__file__).parent / "results/traffic22-0.6B.json"
        data = json.loads(archive.read_bytes())
        for method in ("v1", "vector"):
            window = next(w for w in data["windows"] if w["method"] == method)
            self.assertEqual(len(window["responses"]), 128)
            for key, trial in zip(window["order"], window["responses"], strict=True):
                args = (data["prefixes"][key], data["scalar"][key]["ids"], trial["trace"], method)
                expected = trace22.verify(*args)
                self.assertEqual(verify(*args), dict(expected, override_calls=0, override_extra=0))
        for key, trial in data["scalar"].items():
            stats = verify(data["prefixes"][key], trial["ids"], trial["trace"], "scalar")
            self.assertEqual(stats["calls"], len(trial["ids"]) - 1)

    def test_override_uses_actual_overlap(self):
        # The local one-token match suggests 89999. The fitted table overrides it.
        prefix = [594, 89999, 10061]
        ids = [594, 15442, 279, 13027, STOP]
        for mode in ("draft", "nova"):
            self.assertEqual(
                verify(prefix, ids, [[4, 4, 1]], mode),
                dict(
                    calls=1, fallback_calls=0, fallback_extra=0, override_calls=1, override_extra=3
                ),
            )
            with self.assertRaises(ValueError):
                verify(prefix, ids, [[4, 4, 0]], mode)
            with self.assertRaises(ValueError):
                verify(prefix, [594, 89999, STOP], [[4, 2, 1]], mode)
        verify(prefix, [594, 89999, STOP], [[4, 2, 1]], "vector")
        with self.assertRaises(ValueError):
            verify(prefix, ids, [[4, 4, 1]], "vector")

    def test_preserve_local_suffix(self):
        for mode in ("draft", "nova"):
            # Equal length matches use the most recent occurrence.
            result = verify([7, 9, 7, 8], [7, 8, 7, 8, STOP], [[4, 4, 1]], mode)
            self.assertEqual(result["override_calls"], 0)
            self.assertEqual(result["fallback_calls"], 0)
            # A longer match takes precedence even with a known table context.
            verify([10061, 594, 88, 10061], [594, 88, STOP], [[4, 2, 2]], mode)
            verify([7] * 30, [7, 7, STOP], [[4, 2, 24]], mode)

    def test_no_lookahead_and_full_final_lane(self):
        seen = []

        def proposals(history, overlap):
            seen.append((tuple(history), overlap))
            return [10, 11, 12, 13, 14, 15, 16]

        ids = [5, 10, 11, 12, 99, 10, 11, 12, 13, 14, 15, 16, STOP]
        trace = [[4, 4, 0], [8, 8, 0]]
        with patch("trace23.draft23.propose", side_effect=proposals):
            stats = verify([42], ids, trace, "nova")
            self.assertEqual(seen, [((42, 5), 0), ((42, 5, 10, 11, 12, 99), 0)])
            self.assertEqual((stats["fallback_calls"], stats["fallback_extra"]), (2, 10))
            for lane in (1, 3, 5, 11):
                altered = ids.copy()
                altered[lane] += 1
                with self.assertRaises(ValueError):
                    verify([42], altered, trace, "nova")

    def test_first_mismatch_and_stop(self):
        for mode in ("draft", "nova"):
            self.assertEqual(verify([2], [STOP], [], mode)["calls"], 0)
            verify([42], [0, 5692, 151643], [[4, 2, 0]], mode)
            verify([42], [0, 5692, 594, 264], [[4, 3, 0]], mode, 4)
            stats = verify([42], [0, 5692, 87, 42], [[4, 2, 0], [1, 1, 0]], mode, 4)
            self.assertEqual((stats["fallback_calls"], stats["fallback_extra"]), (1, 1))
            with self.assertRaises(ValueError):
                verify([42], [0, 5692, 87, 42], [[4, 3, 0]], mode, 4)

    def test_corruption(self):
        valid = dict(prefix=[42], ids=[0, STOP], trace=[[4, 1, 0]], mode="nova")
        for field, variants in {
            "prefix": ([], None, [True], [-1], [151936]),
            "ids": ([], [False, STOP], [4, 5], [151936, STOP], [STOP, 5, STOP]),
            "limit": (False, 1, 0, 1.5),
            "mode": ("adaptive", None),
            "trace": (
                None,
                [],
                [None],
                [[4, 1]],
                [[4, 1, 0], [4, 1, 0]],
                [[4, 1, 1]],
                [[4, 1, False]],
                [[4, True, 0]],
                [[4.0, 1, 0]],
                [[4, 2, 0]],
                [[1, 1, 0]],
            ),
        }.items():
            for value in variants:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    verify(**{**valid, field: value})
