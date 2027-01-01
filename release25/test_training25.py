"""Synthetic timing and tamper tests, plus an opt-in CPU check of the new code."""

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import train_verify25 as audit
else:
    import train_verify25 as audit


def fixture(steps=640):
    """Build synthetic D/E pairs from archived D checks. Never write these to disk."""
    name = "training.json" if steps == 640 else "extended.json"
    data = json.loads((audit.ROOT / "release24/results" / name).read_text(encoding="utf-8"))
    data.update(
        schema=audit.SCHEMA,
        config=audit.configuration(steps),
        campaign_seconds=1000,
        game_monitor=False,
        gpu="test-only",
    )
    mj = 10
    for pair, order in zip(data["pairs"], audit.ORDERS):
        old = next(r for r in pair["runs"] if r["arm"] == "D")
        pair["runs"] = []
        for arm in order:
            r = deepcopy(old)
            optimized = arm == "E"
            r.update(
                arm=arm,
                start_mj=mj,
                end_mj=mj + (800000 if optimized else 1000000),
                game_start=False,
                game_end=False,
            )
            mj = r["end_mj"] + 1
            if optimized:
                for key in ("capture_seconds", "complete_seconds", "checkpoint_seconds"):
                    r[key] *= 0.8
                for c in r["checks"]:
                    c["seconds"] *= 0.8
                    c["batched_nll"] = c["nll"] if c["step"] else None
                    c["explicit"] = c["step"] in (0, steps) or audit.near_target(c["nll"])
                r["checks"][-1]["batched_nll"] += 0.00001
                r["targets"] = audit.prev.targets(r["checks"])
                r["target"] = r["targets"]["2.0"]
            pair["runs"].append(r)
    return data


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fixture()

    def test_summary_order_and_units(self):
        for report in (self.data, fixture(1280)):
            out = audit.verify(report)
            self.assertEqual(len(out["pair_details"]), 4)
            self.assertEqual([r["order"] for r in out["pair_details"]], list(audit.ORDERS))
            self.assertAlmostEqual(out["max_scorer_error"], 0.00001)
            self.assertAlmostEqual(out["speedup"], 1.25)
            self.assertAlmostEqual(out["energy_saving_pct"], 20.0)
            self.assertEqual(out["optimized_j"], 800)
            self.assertEqual(out["identical_finals"], 4)
            self.assertEqual(out["identical_moments"], 4)
            self.assertEqual(out["identical_loss_traces"], 4)
            self.assertEqual(out["targets"]["2.5"]["wins"], 4)
            self.assertAlmostEqual(out["targets"]["2.5"]["speedup"], 1.25)
            if out["steps"] == 640:
                self.assertIsNone(out["targets"]["2.0"]["speedup"])
            else:
                self.assertIn("optimized_improvement_after_640", out)

    def test_final_comparison(self):
        data = deepcopy(self.data)
        check = data["pairs"][0]["runs"][1]["checks"][-1]
        check["batched_nll"] = check["nll"] + 0.00011
        with self.assertRaisesRegex(ValueError, "FP32 scorer difference"):
            audit.verify(data)

    def test_rescore_near_threshold_and_report_explicit_hit(self):
        data = deepcopy(self.data)
        run = data["pairs"][0]["runs"][1]
        check = run["checks"][1]
        check.update(nll=2.49998, batched_nll=2.50002, explicit=False)
        run["targets"] = audit.prev.targets(run["checks"])
        with self.assertRaisesRegex(ValueError, "scorer selection"):
            audit.verify(data)
        check["explicit"] = True
        out = audit.verify(data)
        self.assertEqual(out["pair_details"][0]["targets"]["2.5"]["optimized"]["step"], 80)
        self.assertAlmostEqual(out["max_scorer_error"], 0.00004)

    def test_inputs_counters_reload_and_trace(self):
        for key, value in (
            ("losses", [2] * 640),
            ("replays", 126),
            ("changed", 51),
            ("moment_pairs", 52),
            ("steps_max", 641),
            ("updates_per_replay", 1),
            ("post_capture_steps", [6, 6]),
            ("end_mj", 1),
            ("target", {}),
            ("consumed_sha256", "0" * 64),
            ("reload_sha256", "3" * 64),
            ("complete_seconds", float("nan")),
            ("reload_nll", 0.5),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["pairs"][0]["runs"][1][key] = value
                with self.assertRaises(ValueError):
                    audit.verify(data)

    def test_stale_intermediate_score(self):
        data = deepcopy(self.data)
        data["pairs"][0]["runs"][1]["checks"][1]["batched_nll"] += 0.00001
        with self.assertRaisesRegex(ValueError, "batched score must be used"):
            audit.verify(data)


@unittest.skipUnless(os.environ.get("X288_TRAIN_CPU_TEST") == "1", "optional CPU PyTorch test")
class Model(unittest.TestCase):
    def test_packed_transfers_actual_update_and_reload(self):
        if __package__:
            from . import training25 as train
        else:
            import training25 as train
        torch, old = train.torch, train.old
        torch.set_num_threads(1)
        torch.random.default_generator.manual_seed(2401)
        model = old.GroupDecoder()
        before = train.snapshot(model)
        self.assertEqual(train.fingerprint(before), old.fingerprint(old.snapshot(model)))
        data = torch.randint(0, 256, (9, 33))
        opt = old.prior.optimizer(model, True)
        previous = torch.backends.mkldnn.enabled
        try:
            torch.backends.mkldnn.enabled = False
            with torch.autocast("cpu", dtype=torch.bfloat16, cache_enabled=False):
                old.update(model, opt, data[:1], True)
        finally:
            torch.backends.mkldnn.enabled = previous
        after = train.snapshot(model)
        stats = train.coverage(model, opt, before, after)
        self.assertEqual(
            stats, {**old.coverage(model, opt, before, after), **old.prior.moments(model, opt)}
        )
        self.assertEqual(stats["changed"], 53)
        self.assertEqual(stats["gradients"], 53)
        nll = old.evaluate(model, data)
        self.assertLessEqual(abs(train.batched_score(model, data) - nll), audit.TOLERANCE)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "smoke.pt"
            loaded = train.checkpoint(after, path, data)
            self.assertEqual(loaded["checkpoint_sha256"], audit.digest(path.read_bytes()))
            self.assertEqual(loaded["reload_nll"], nll)
            self.assertEqual(loaded["reload_sha256"], old.fingerprint(after))
            incomplete = dict(after)
            del incomplete["embed.weight"]
            with self.assertRaisesRegex(RuntimeError, "Missing key"):
                train.checkpoint(incomplete, path, data)


if __name__ == "__main__":
    unittest.main()
