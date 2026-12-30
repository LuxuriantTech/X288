"""Offline width tests. Replay uses archived model output only to emulate completed dispatches."""

import json
import unittest
from collections import Counter
from pathlib import Path

from adaptive import LiveWidth
from controller import Controller


def suffix(history, width):
    """Match the longest repeated suffix, choosing the most recent tie."""
    if width == 1:
        return 0, []
    end = len(history) - 1
    overlap, source = 0, end
    for i in range(end):
        if history[i] != history[end]:
            continue
        n = 1
        while n < 24 and n <= i and history[i - n] == history[end - n]:
            n += 1
        if n >= overlap:
            overlap, source = n, i
    period = history[source + 1 :] if overlap else history[-1:]
    return overlap, (period * (width - 1))[: width - 1]


def replay(prefix, ids, limit, method):
    """Use the generation budget for decisions, even if an end marker arrives early."""
    controller = Controller()
    live = LiveWidth()
    hot = False
    history = prefix + ids[:1]
    position = 1
    trace = []
    while position < len(ids):
        left = limit - position
        if method == "controller":
            width = controller.choose(left)
        elif method == "live":
            width = live.choose(left)
        elif method == "v1":
            width = min(8 if hot else 4, 8 if left > 4 else 4 if left > 2 else 2)
        else:
            raise ValueError(method)
        overlap, draft = suffix(history, width)
        # Compare with the recorded model one token at a time after the width decision.
        # The first mismatch still commits the model's correction.
        committed = 0
        for i in range(width):
            target = ids[position]
            position += 1
            committed += 1
            history.append(target)
            if position == len(ids) or i == len(draft) or draft[i] != target:
                break
        trace.append([width, committed, overlap])
        if method == "controller":
            controller.observe(width, committed, overlap)
        elif method == "live":
            live.observe(width, committed)
        hot = committed == width
    return trace


class WidthTests(unittest.TestCase):
    def test_budget_and_independent_requests(self):
        p = Controller()
        self.assertEqual(p.choose(20), 4)
        p.observe(4, 4, 1)
        self.assertEqual([p.choose(left) for left in range(1, 10)], [1, 2, 4, 4, 8, 8, 8, 8, 8])
        self.assertEqual(Controller().choose(20), 4)

    def test_probe_and_recovery(self):
        p = Controller()
        for observation, expected in (
            ((4, 1, 0), 4),
            ((4, 1, 1), 8),
            ((8, 1, 0), 4),
            ((4, 2, 1), 4),
            ((4, 1, 1), 4),
            ((4, 4, 2), 8),
            ((8, 8, 24), 8),
            ((8, 7, 24), 4),
        ):
            p.observe(*observation)
            self.assertEqual(p.choose(15), expected)

    def test_invalid_input_is_atomic(self):
        p = Controller()
        for left in (0, -1, True, 2.0, None):
            with self.assertRaises(ValueError):
                p.choose(left)
        for args in (
            (3, 1, 1),
            (2, 3, 1),
            (8, 0, 0),
            (1, 1, 1),
            (4, 4, 25),
            (4, 2, -1),
            (4, 2, True),
            (4, 1.0, 0),
            (True, 1, 0),
        ):
            with self.assertRaises(ValueError):
                p.observe(*args)
        p.observe(4, 1, 1)
        self.assertEqual(p.choose(10), 8)

    def test_suffix_overlap_and_most_recent_tie(self):
        self.assertEqual(suffix([1, 2, 1, 2], 8), (2, [1, 2, 1, 2, 1, 2, 1]))
        self.assertEqual(suffix([1, 3, 1, 2, 1], 4), (1, [2, 1, 2]))
        self.assertEqual(suffix([9] * 40, 4), (24, [9] * 3))
        self.assertEqual(suffix([1, 2], 4), (0, [2] * 3))

    def test_future_stop_does_not_change_width(self):
        # The first block has no prior knowledge of the actual output length.
        self.assertEqual(replay([2, 1], [1, 151645], 48, "controller"), [[4, 1, 1]])
        self.assertEqual(replay([2, 1], [1, 151645], 2, "controller"), [[1, 1, 0]])
        self.assertEqual(replay([2, 1], [151645], 48, "controller"), [])

    def test_archived_development_replay(self):
        path = Path(__file__).resolve().parent / "results/live.json"
        data = json.loads(path.read_bytes())
        self.assertEqual(len(data["rows"]), 240)
        counts = Counter()
        for row in data["rows"]:
            args = row["prefix"], row["ids"], data["max_tokens"]
            for method in ("v1", "live"):
                self.assertEqual(replay(*args, method), row[method]["trace"])
            trace = replay(*args, "controller")
            self.assertEqual(sum(step[1] for step in trace), len(row["ids"]) - 1)
            counts.update(step[0] for step in trace)
        self.assertEqual(counts, {1: 176, 2: 169, 4: 7152, 8: 736})


if __name__ == "__main__":
    unittest.main()
