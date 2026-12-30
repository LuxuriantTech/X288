"""Offline v2.2 draft reconstruction and development replay. No accelerator required."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import struct
import unittest

from controller import Controller
from test_controller import replay, suffix
from width22 import DEFAULT, PRIOR, Width22, propose

RESULTS = Path(__file__).resolve().parent / "results"
VOCAB = 151936
WIDTHS = (1, 2, 4, 8)


def rebuild(pairs, size=128):
    """Fit only next-output transitions whose source has no previous occurrence."""
    transitions = defaultdict(Counter)
    totals = Counter()
    for prefix, ids in pairs:
        seen = set(prefix)
        for token, target in zip(ids, ids[1:]):
            if token not in seen:
                transitions[token][target] += 1
                totals[target] += 1
            seen.add(token)

    def winner(counts):
        return min(counts, key=lambda token: (-counts[token], token))

    default = winner(totals)
    ranked = []
    for source, counts in transitions.items():
        target = winner(counts)
        gain = counts[target] - counts[default]
        if target != default:
            ranked.append((-gain, source, target))
    table = {k: v for _, k, v in sorted(ranked)[:size]}
    return default, table, totals.total(), len(transitions)


def draft(history, width, fallback):
    overlap, guess = suffix(history, width)
    if fallback and not overlap and width > 1:
        guess = propose(history[-1])[: width - 1]
    return overlap, guess


def simulate(prefix, ids, limit, policy, fallback):
    """Consume only verified output, with the same horizon even for early stops."""
    history = prefix + ids[:1]
    pos = 1
    trace = []
    while pos < len(ids):
        width = policy.choose(limit - pos)
        overlap, guess = draft(history, width, fallback)
        # The archived greedy token becomes available only after choosing and drafting.
        for committed in range(1, width + 1):
            target = ids[pos]
            history.append(target)
            pos += 1
            if pos == len(ids) or committed == width or guess[committed - 1] != target:
                break
        policy.observe(width, committed, overlap)
        trace.append([width, committed, overlap])
    return trace


class Width22Tests(unittest.TestCase):
    def test_budget_and_full_block_gate(self):
        p = Width22()
        for update, expected in (
            ((4, 1, 1), 4),
            ((4, 4, 0), 8),
            ((8, 8, 24), 8),
            ((8, 1, 0), 4),
            ((4, 3, 1), 4),
            ((4, 4, 1), 8),
        ):
            p.observe(*update)
            self.assertEqual(p.choose(20), expected)
        self.assertEqual([p.choose(i) for i in range(1, 6)], [1, 2, 4, 4, 8])
        self.assertEqual(Width22().choose(20), 4)

    def test_invalid_input_is_atomic(self):
        p = Width22()
        p.observe(4, 4, 0)
        for left in (0, -3, True, 2.0):
            with self.assertRaises(ValueError):
                p.choose(left)
        for update in (
            (1, 1, 3),
            (2, 3, 0),
            (3, 1, 0),
            (4, 1, -1),
            (4, 1, 25),
            (True, 1, 0),
            (8, 0, 0),
            (4, 1.0, 0),
            (4, 2, False),
        ):
            with self.assertRaises(ValueError):
                p.observe(*update)
            self.assertEqual(p.choose(20), 8)

    def test_only_zero_overlap_uses_prior(self):
        self.assertEqual(draft([279, 31, 279], 4, True), (1, [31, 279, 31]))
        self.assertEqual(draft([31, 279], 4, True), (0, propose(279)[:3]))
        self.assertEqual(draft([31, 279], 1, True), (0, []))
        self.assertEqual(propose(151935)[0], DEFAULT)
        self.assertEqual(propose(15), [15] * 7)  # a self-loop must terminate

    def test_early_stop_and_first_correction(self):
        first, second = propose(1447)[:2]
        prefix = [80]
        short = simulate(prefix, [1447, 151645], 48, Width22(), True)
        self.assertEqual(short, [[4, 1, 0]])
        corrected = simulate(prefix, [1447, first, 151645], 48, Width22(), True)
        self.assertEqual(corrected, [[4, 2, 0]])
        capped = simulate(prefix, [1447, first, second, 151645], 4, Width22(), True)
        self.assertEqual(capped, [[4, 3, 0]])

    def test_prior_source(self):
        payload = (RESULTS / "live.json").read_bytes()
        self.assertEqual(
            sha256(payload).hexdigest(),
            "d7746fb1e5a245b8f86745335c5b3d5e6de3ee4df8d019203028044995f0fec9",
        )
        rows = json.loads(payload)["rows"]
        self.assertEqual(len(rows), 240)
        pairs = [(r["prefix"], r["ids"]) for r in rows]
        self.assertEqual(rebuild(pairs), (DEFAULT, PRIOR, 5314, 1164))
        self.assertEqual(rebuild(reversed(pairs))[:2], (DEFAULT, PRIOR))
        self.assertEqual(len(PRIOR), 128)
        self.assertTrue(all(0 <= t < VOCAB for t in [DEFAULT, *PRIOR, *PRIOR.values()]))

    def test_dense_gpu_layouts(self):
        flat, rows = sha256(), sha256()
        for token in range(VOCAB):
            flat.update(struct.pack("<i", PRIOR.get(token, DEFAULT)))
            rows.update(struct.pack("<7i", *propose(token)))
        self.assertEqual(
            flat.hexdigest(), "45124a2fccd50231bf399239e15409637a1d587dac898d6137725e66cf29daac"
        )
        self.assertEqual(
            rows.hexdigest(), "cdd43b4de16a67a63f12159f81585ac085dc089843399212c39ca281c739b884"
        )

    def test_replay_development_only(self):
        training = json.loads((RESULTS / "live.json").read_bytes())["rows"]
        data = json.loads((RESULTS / "speed-2.1.json").read_bytes())
        records = list(data["rows"].values())
        self.assertEqual(len(records), 128)
        for field in ("prefix", "ids"):
            previous = {tuple(r[field]) for r in training}
            current = {
                tuple(r[field] if field == "prefix" else r["scalar"]["ids"]) for r in records
            }
            self.assertTrue(previous.isdisjoint(current))

        counts = defaultdict(Counter)
        for r in records:
            args = r["prefix"], r["scalar"]["ids"], data["max_tokens"]
            traces = {
                "v1": replay(*args, "v1"),
                "adaptive": simulate(*args, Controller(), False),
                "width": simulate(*args, Width22(), False),
                "prior": simulate(*args, Controller(), True),
                "both": simulate(*args, Width22(), True),
            }
            self.assertEqual(len(r["passes"]), 3)
            for trial in r["passes"]:
                for key in ("v1", "adaptive"):
                    self.assertEqual(trial[key]["ids"], args[1])
                    self.assertEqual(trial[key]["trace"], traces[key])
            for mode, trace in traces.items():
                self.assertEqual(sum(t[1] for t in trace), len(args[1]) - 1)
                counts[mode].update(t[0] for t in trace)

        self.assertEqual(counts["both"], {1: 97, 2: 83, 4: 3800, 8: 172})
        calibration = json.loads((RESULTS / "width-calibration.json").read_bytes())["40"]
        costs = {w: median(calibration[str(w)]) for w in WIDTHS}
        for mode, estimate in {
            "v1": 12.791445,
            "adaptive": 12.800618,
            "width": 12.790760,
            "prior": 11.168754,
            "both": 11.166309,
        }.items():
            seconds = sum(costs[w] * counts[mode][w] for w in WIDTHS) / 1e6
            self.assertAlmostEqual(seconds, estimate, places=6, msg=mode)


if __name__ == "__main__":
    unittest.main()
