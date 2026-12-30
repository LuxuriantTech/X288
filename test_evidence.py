"""Offline regression and evidence-corruption tests. All mutations stay in memory."""

import random
import unittest
from statistics import median
from unittest.mock import patch

import audit
from adaptive import Adaptive, LiveWidth


class PolicyTests(unittest.TestCase):
    def test_pilot_backoff_and_recovery(self):
        pilot = Adaptive()
        for left in (12, 11, 10):
            self.assertEqual(pilot.choose(left), (2, 1))
            pilot.observe(2, 1)
        self.assertEqual(pilot.choose(9), (1, 3))
        self.assertEqual(pilot.choose(2), (1, 2))
        pilot.observe(1, 3)
        self.assertEqual(pilot.choose(6), (2, 1))
        pilot.observe(2, 2)
        self.assertEqual(pilot.choose(4), (4, 1))
        self.assertEqual(pilot.choose(1), (1, 1))

    def test_live_causal_prefix_and_request_isolation(self):
        policy = LiveWidth()
        for width in (4, 4, 2, 2, 1, 2):
            self.assertEqual(policy.choose(20), width)
            self.assertEqual(policy.choose(20), width)  # choosing alone is read-only
            policy.observe(width, 1)
        fresh = LiveWidth()
        self.assertEqual(fresh.choose(20), 4)
        fresh.observe(4, 4)
        self.assertEqual([fresh.choose(n) for n in (10, 4, 2, 1)], [8, 4, 2, 1])
        self.assertEqual(policy.choose(20), 2)

    def test_invalid_updates(self):
        for policy in (LiveWidth(), Adaptive()):
            with self.assertRaises(ValueError):
                policy.choose(0)
            for args in ((3, 1), (2, 3), (4, 0), (1, 4)):
                with self.subTest(policy=type(policy), args=args), self.assertRaises(ValueError):
                    policy.observe(*args)

    def test_replay_honors_horizon_not_future_stop(self):
        def replay(trace, n, mode="live", horizon=6):
            row = dict(prefill_us=2, decode_us=5, wall_us=8, trace=trace)
            audit.check_step(row, n, mode, True, horizon)

        replay([], 1)
        replay([[4, 1, 0]], 2)  # EOS arrived before the six-token cap
        replay([[4, 4, 3], [1, 1, 0]], 6)
        replay([[4, 4, 3], [2, 1, 0]], 6, "v1")
        for trace, n in (
            ([[1, 1, 0]], 2),
            ([[4, 4, 3], [2, 1, 0]], 6),
            ([[4, 4, 3]], 6),
            ([[4, 5, 3]], 6),
            ([[4, 2, 0]], 2),
        ):
            with self.subTest(trace=trace), self.assertRaises(ValueError):
                replay(trace, n)

    def test_fixed_burst_cannot_be_split(self):
        row = dict(prefill_us=2, decode_us=5, wall_us=8, trace=[[2, 1, 0]] * 3 + [[1, 3, 0]])
        audit.check_step(row, 7, "v2", False)
        row["trace"][-1:] = [[1, 2, 0], [1, 1, 0]]
        with self.assertRaises(ValueError):
            audit.check_step(row, 7, "v2", False)


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queries = {q["id"]: q for q in audit.cases()}

    def reject(self, path, changed, check, *args):
        read = audit.read
        with patch.object(audit, "read", lambda p: changed if str(p) == path else read(p)):
            with self.assertRaises(ValueError):
                check(*args)

    def test_original_three_seed_concentration(self):
        prompts = audit.read("holdout/inputs.json")
        runs = audit.read("results/v1-times.json")
        result = audit.history(prompts)
        pairs = {}
        for case in prompts:
            # Reduce repeats inside each seed first, then reduce the three seeds.
            pairs[case] = [
                sorted(sorted(run["decode_us"][case][m])[1] for run in runs.values())[1]
                for m in ("w12", "v1")
            ]
        savings = sorted((a - b for a, b in pairs.values()), reverse=True)
        self.assertEqual(result["order"][:3], ["number_words", "paper_folding", "lease_queue"])
        self.assertAlmostEqual(sum(savings[:3]), 203778.4, places=1)
        self.assertAlmostEqual(sum(savings), 369000.5, places=1)
        self.assertAlmostEqual(result["share"], sum(savings[:3]) / sum(savings))
        self.assertAlmostEqual(result["share"] * 100, 55.22, places=2)
        a, b = map(sum, zip(*pairs.values()))
        self.assertAlmostEqual(result["ratio"], a / b)
        runs["10101"]["decode_us"]["number_words"]["w12"].pop()
        self.reject("results/v1-times.json", runs, audit.history, prompts)

    def test_live_totals_and_order(self):
        data = audit.read("results/live.json")
        rows = data["rows"]
        summary = audit.interactive(rows, self.queries)["categories"]["All"]
        self.assertEqual((len(rows), summary["tokens"], summary["ended"]), (240, 10924, 22))
        self.assertEqual((summary["scored"], summary["correct"]), (140, 0))
        rng = random.Random(2206)
        lengths = sorted({len(r["prefix"]) for r in rows})
        rng.shuffle(lengths)
        self.assertEqual(list(dict.fromkeys(len(r["prefix"]) for r in rows)), lengths)
        for row in rows:
            order = ["scalar", "v1", "live"]
            rng.shuffle(order)
            self.assertEqual(row["order"], order)
        for m in audit.MODES:
            decode = sum(r[m]["decode_us"] for r in rows)
            wall = sum(r[m]["wall_us"] for r in rows)
            self.assertAlmostEqual(summary["methods"][m]["tps"], 10684e6 / decode)
            self.assertAlmostEqual(summary["methods"][m]["request_tps"], 10924e6 / wall)

    def test_live_corruption(self):
        for fault in (
            "duplicate",
            "order",
            "wall",
            "nan",
            "scalar",
            "overlap",
            "early_eos",
            "missing_eos",
            "grade",
            "numeric_grade",
        ):
            with self.subTest(fault=fault):
                rows = audit.read("results/live.json")["rows"]
                r = next(x for x in rows if x["correct"] is False)
                if fault == "duplicate":
                    rows[-1] = rows[0]
                elif fault == "order":
                    r["order"].reverse()
                elif fault == "wall":
                    r["live"]["wall_us"] = r["live"]["decode_us"]
                elif fault == "nan":
                    r["v1"]["prefill_us"] = float("nan")
                elif fault == "scalar":
                    r["scalar"]["ids"][0] ^= 1
                elif fault == "overlap":
                    r["scalar"]["trace"][0][2] = 1
                elif fault in ("early_eos", "missing_eos"):
                    short = next(x for x in rows if 1 < len(x["ids"]) < 48)
                    for record in [short] + [short[m] for m in audit.MODES]:
                        if fault == "early_eos":
                            record["ids"][0] = 151645
                        else:
                            record["ids"][-1] = 42
                else:
                    r["correct"] = True if fault == "grade" else 0
                with self.assertRaises(ValueError):
                    audit.interactive(rows, self.queries)

    def test_retrieval(self):
        counts = audit.lookup()
        self.assertEqual([counts[s]["exact"] for s in audit.SIZES], [1, 13, 15, 16])
        self.assertEqual([counts[s]["restricted"] for s in audit.SIZES], [4, 15, 15, 16])
        path = "results/find-0.6B-w12.json"
        for fault in ("question", "grade", "grammar", "parity", "token"):
            with self.subTest(fault=fault):
                data = audit.read(path)
                row = data["rows"][0]
                if fault == "question":
                    row["question"] += "?"
                elif fault == "grade":
                    row["correct"] = not row["correct"]
                elif fault == "grammar":
                    row["restricted_ids"][0] ^= 1
                elif fault == "parity":
                    row["scalar"]["ids"][0] ^= 1
                else:
                    row["scalar"]["ids"][0] = row["live"]["ids"][0] = -1
                self.reject(path, data, audit.lookup)

    def test_energy_units_and_windows(self):
        windows = audit.read("results/live.json")["energy"]
        result = audit.energy(windows)
        for m in audit.MODES:
            group = [w for w in windows if w["method"] == m]
            joules = [(w["end_mj"] - w["start_mj"]) * 0.001 for w in group]
            self.assertAlmostEqual(result[m]["jpt"], median(joules) / 384)
            self.assertAlmostEqual(
                result[m]["power"], median(j / w["seconds"] for j, w in zip(joules, group))
            )
        for change in (
            dict(tokens=383),
            dict(seconds=0),
            dict(end_mj=float("inf")),
            dict(end_mj=windows[-1]["start_mj"]),
            dict(round=1),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit.energy(windows[:-1] + [{**windows[-1], **change}])
        with self.assertRaises(ValueError):
            audit.energy(windows[::-1])

    def test_scale_schedule_and_aggregation(self):
        prompts = audit.read("holdout/inputs.json")
        ref = audit.read("holdout/records.json")
        results = audit.scale(prompts, ref)
        path = "results/0.6B-w12.json"
        data = audit.read(path)
        for m in audit.FIXED:
            stats = results["0.6B-w12"]["methods"][m]
            for name, field, tokens in (
                ("request_tps", "wall_us", 32),
                ("decode_tps", "decode_us", 31),
            ):
                total = sum(sorted(t[field] for t in row[m])[1] for row in data["rows"].values())
                self.assertAlmostEqual(stats[name], 12 * tokens * 1e6 / total)
        data["order"][0].reverse()
        self.reject(path, data, audit.scale, prompts, ref)

    def test_integer_text_must_match_tokens(self):
        path = "results/integers.json"
        data = audit.read(path)
        self.assertEqual(len(data["rows"]), 140)
        audit.integers(self.queries)
        row = next(iter(data["rows"].values()))
        row["text"] = "0" if row["text"] != "0" else "1"
        self.reject(path, data, audit.integers, self.queries)

    def test_peer_cache_reuse_and_repeat_divergence(self):
        path = "peers/llama.json"
        ref = audit.read("holdout/records.json")
        for fault in ("cache", "repeat"):
            with self.subTest(fault=fault):
                data = audit.read(path)
                entry = next(iter(data["trials"][1].values()))
                if fault == "cache":
                    entry["server"]["cache_n"] = 1
                else:
                    entry["ids"][0] ^= 1
                self.reject(path, data, audit.peers, ref)


if __name__ == "__main__":
    unittest.main()
