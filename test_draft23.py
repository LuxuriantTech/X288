"""Offline v2.3 proposal tests. All source traffic predates v2.3."""

from collections import Counter
from hashlib import sha256
import json
import struct
import unittest

import draft23
from test_controller import suffix
from width22 import Width22, propose as prior22


def replay(prefix, ids, limit, table=None, gate="confidence"):
    """Read each archived prediction only after choosing the width and guesses."""
    policy = Width22()
    history = list(prefix) + ids[:1]
    trace = []
    pos = 1
    while pos < len(ids):
        width = policy.choose(limit - pos)
        overlap, draft = suffix(history, width)
        if width > 1 and table is None and not overlap:
            draft = prior22(history[-1])
        if width > 1 and table is not None and overlap < 2:
            flag, guess = table[draft23._match(table, history)]
            if not overlap or gate == "always" or (gate == "confidence" and flag):
                draft = guess
        for count in range(1, width + 1):
            token = ids[pos]
            history.append(token)
            pos += 1
            if pos == len(ids) or count == width or token != draft[count - 1]:
                break
        trace.append([width, count, overlap])
        policy.observe(width, count, overlap)
    return trace


class DraftTests(unittest.TestCase):
    def test_packed_rows(self):
        blob = draft23.gpu_table()
        self.assertEqual(len(blob), 29101 * 40)
        self.assertEqual(
            sha256(blob).hexdigest(),
            "468eda09027950332469a3fbdb1152d801df878470dfb129c68434091f27210c",
        )
        previous = -1
        for lo, hi, flag, *draft in struct.iter_unpack("<10I", blob):
            key = (hi << 32) + lo
            self.assertGreater(key, previous)
            self.assertIn(flag, (0, 1))
            self.assertTrue(all(0 <= token < 151936 for token in draft))
            previous = key
            context = []
            while key:
                key, value = divmod(key, 1 << 18)
                self.assertTrue(1 <= value <= 151936)
                context.insert(0, value - 1)
            self.assertLessEqual(len(context), 3)
            # ID 151935 has no observed successor. The empty key supplies its guesses.
            history = context or [151935]
            self.assertEqual(draft23.propose(history, 0), draft)
            self.assertEqual(draft23.propose(history, 1), draft if flag else None)
            self.assertIsNone(draft23.propose(history, 2))

    def test_deterministic_fit_and_training_inventory(self):
        pairs = list(draft23._records(True))
        self.assertEqual(len(pairs), 592)
        self.assertEqual(sum(len(ids) - 1 for _, ids in pairs), 26636)
        table = draft23._table()
        self.assertEqual(draft23._fit(reversed(pairs)), table)
        self.assertEqual(Counter(map(len, table)), {0: 1, 1: 2666, 2: 10856, 3: 15578})
        self.assertEqual(sum(flag for flag, _ in table.values()), 2606)

    def test_history_backoff_and_cycles(self):
        self.assertEqual(draft23._pack((0,)), 1)
        self.assertEqual(draft23._pack((2, 0)), (3 << 18) + 1)
        self.assertEqual(draft23._match({(): 0, (0, 2): 0}, [4, 7, 0, 2]), (0, 2))
        self.assertEqual(draft23._match({(): 0}, [1, 2, 3]), ())
        table = draft23._fit([([5, 6], [8, 8, 8, 8, 8])] * 3)
        self.assertEqual(table[(8, 8)], (True, (8,) * 7))
        self.assertFalse(table[(8,)][0])
        self.assertEqual(draft23.propose([1, 2, 3, 4], 0), draft23.propose([9, 2, 3, 4], 0))
        candidate = draft23.propose([0], 0)
        candidate[0] = -1
        self.assertGreaterEqual(draft23.propose([0], 0)[0], 0)
        for history, overlap in (([], 0), ([0], -1), ([0], 25), ([0], True)):
            with self.assertRaises(ValueError):
                draft23.propose(history, overlap)

    def test_first_mismatch_and_early_stop(self):
        fixed = {(): (False, (10, 11, 12, 13, 14, 15, 16))}
        self.assertEqual(replay([8], [9, 151645], 48, fixed), [[4, 1, 0]])
        self.assertEqual(replay([8], [9, 10, 151645], 48, fixed), [[4, 2, 0]])
        self.assertEqual(replay([8], [9, 10, 11, 12], 4, fixed), [[4, 3, 0]])
        self.assertEqual(replay([8], [9, 10], 2, fixed), [[1, 1, 0]])

    def test_seven_matching_guesses_commit_eight(self):
        fixed = {(): (False, tuple(range(10, 17)))}
        ids = [5, 10, 11, 12, 13, *range(10, 18)]
        self.assertEqual(replay([99], ids, len(ids), fixed), [[4, 4, 0], [8, 8, 0]])

    def test_development_replay(self):
        pairs = list(draft23._records(False))
        self.assertEqual(len(pairs), 368)
        self.assertEqual(sum(len(ids) - 1 for _, ids in pairs), 16500)
        training_prompts = {tuple(p) for p, _ in pairs}
        training_answers = {tuple(ids) for _, ids in pairs}
        table = draft23._fit(pairs)
        self.assertEqual(len(table), 18431)
        expected = {
            "0.6B": [4126, 3790, 3773, 3976],
            "1.7B": [1635, 1518, 1510, 1591],
            "4B": [1630, 1539, 1536, 1616],
        }
        for size, counts in expected.items():
            path = draft23._ROOT / f"traffic22-{size}.json"
            data = json.loads(path.read_bytes())
            traces = {}
            totals = [0] * 4
            for key, prefix in data["prefixes"].items():
                ids = data["scalar"][key]["ids"]
                self.assertNotIn(tuple(prefix), training_prompts)
                self.assertNotIn(tuple(ids), training_answers)
                args = prefix, ids, data["limit"]
                traces[key] = replay(*args)
                totals[0] += len(traces[key])
                for i, gate in enumerate(("never", "confidence", "always"), 1):
                    trace = replay(*args, table, gate)
                    self.assertEqual(sum(c for _, c, _ in trace), len(ids) - 1)
                    totals[i] += len(trace)
            self.assertEqual(totals, counts)
            windows = [window for window in data["windows"] if window["method"] == "vector"]
            self.assertTrue(windows)
            for window in windows:
                self.assertEqual(sorted(window["order"]), sorted(traces))
                for key, response in zip(window["order"], window["responses"], strict=True):
                    self.assertEqual(response["ids"], data["scalar"][key]["ids"])
                    self.assertEqual(response["trace"], traces[key])


if __name__ == "__main__":
    unittest.main()
