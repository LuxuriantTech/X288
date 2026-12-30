"""CPU-only trace replay checks, including negative controls for each decision."""

import json
from pathlib import Path
import unittest

from trace22 import verify

STOP = 151645


class TestTrace22(unittest.TestCase):
    def test_recorded_21_traces(self):
        data = json.loads((Path(__file__).parent / "results/speed-2.1.json").read_bytes())
        self.assertEqual(len(data["rows"]), 128)
        for key, row in data["rows"].items():
            for mode in ("scalar", "v1", "adaptive"):
                trial = (row if mode == "scalar" else row["passes"][0])[mode]
                with self.subTest(case=key, mode=mode):
                    stats = verify(row["prefix"], row["scalar"]["ids"], trial["trace"], mode)
                    self.assertEqual(
                        stats, dict(calls=len(trial["trace"]), fallback_calls=0, fallback_extra=0)
                    )

    def test_fallback_final_lane_and_widening(self):
        # Three draft matches, an arbitrary fourth prediction, then seven matches and EOS.
        ids = [0, 5692, 594, 264, 220, 16, 13, 5692, 594, 264, 22756, 279, STOP]
        trace = [[4, 4, 0], [8, 8, 0]]
        for mode in ("prior", "vector"):
            self.assertEqual(
                verify([42], ids, trace, mode), dict(calls=2, fallback_calls=2, fallback_extra=10)
            )
            for i in (1, 3, 5, 11):
                changed = ids.copy()
                changed[i] += 1
                with self.subTest(mode=mode, lane=i), self.assertRaises(ValueError):
                    verify([42], changed, trace, mode)
        with self.assertRaises(ValueError):
            verify([42], ids, trace, "width")

    def test_prior_correction_and_budget(self):
        # A miss commits the verifier token. The last scalar call is never a fallback.
        ids = [0, 5692, 87, 42]
        self.assertEqual(
            verify([1], ids, [[4, 2, 0], [1, 1, 0]], "prior", 4),
            dict(calls=2, fallback_calls=1, fallback_extra=1),
        )
        verify([1], [0, 5692, 594, 264], [[4, 3, 0]], "vector", 4)
        verify([1], [0, 5692, STOP], [[4, 2, 0]], "prior")
        verify([1], [0, 0, STOP], [[4, 2, 0]], "width")
        with self.assertRaises(ValueError):
            verify([1], [0, 0, STOP], [[4, 2, 0]], "prior")

    def test_suffix_recency_periodicity_and_cap(self):
        # Both previous occurrences match one token. The latest one predicts 8.
        for mode in ("v1", "adaptive", "width", "prior", "vector"):
            stats = verify([7, 9, 7, 8], [7, 8, 7, 8, STOP], [[4, 4, 1]], mode)
            self.assertEqual(stats["fallback_calls"], 0)
            with self.assertRaises(ValueError):
                verify([7, 9, 7, 8], [7, 9, STOP], [[4, 2, 1]], mode)
        verify([7] * 30, [7, 7, STOP], [[4, 2, 24]], "prior")
        # A longer older match wins over a shorter more recent match.
        verify([5, 6, 8, 6, 5], [6, 8, STOP], [[4, 2, 2]], "vector")

    def test_policy_difference_without_stop_lookahead(self):
        # A miss on a one-token suffix triggers only the older controller's probe.
        for mode, second in (("adaptive", 8), ("v1", 4), ("width", 4), ("prior", 4), ("vector", 4)):
            verify([4, 3], [4, 5, STOP], [[4, 1, 1], [second, 1, 0]], mode)
            with self.assertRaises(ValueError):
                verify([4, 3], [4, 5, STOP], [[4, 1, 1], [12 - second, 1, 0]], mode)
        verify([2], [4, 151643], [[2, 1, 0]], "v1", 2)
        verify([2], [4, 151643], [[1, 1, 0]], "width", 2)
        self.assertEqual(verify([2], [STOP], [], "prior")["calls"], 0)

    def test_invalid_inputs(self):
        baseline = dict(prefix=[3], ids=[4, STOP], trace=[[4, 1, 0]], mode="vector")
        for field, variants in {
            "prefix": ([], None, [True], [-1], [151936]),
            "ids": ([], [False, STOP], [4, 5], [151936, STOP], [STOP, 5, STOP]),
            "limit": (False, 1, 0, 1.5),
            "mode": ("unknown", None),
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
                    verify(**{**baseline, field: value})
