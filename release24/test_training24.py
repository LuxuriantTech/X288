"""Audit tests run with Python alone. X288_TRAIN_CPU_TEST=1 enables one BF16 model test."""

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest

if __package__:
    from . import training_verify as audit
else:
    import training_verify as audit


def fixture(steps=640):
    base = audit.base
    train, val, manifest = base.corpus()
    report = dict(
        schema=audit.SCHEMA,
        config=audit.configuration(steps),
        corpus=manifest,
        validation_sha256=audit.digest(val),
        val_tokens=len(val) // 257 * 256,
        gpu="synthetic",
        driver="synthetic",
        torch="synthetic",
        python="synthetic",
        cuda="synthetic",
        setup_seconds=1.0,
        campaign_seconds=100,
        pairs=[],
        game_monitor=False,
        boundary_hook=True,
    )
    energy = 100
    for seed, order in zip(base.SEEDS, audit.ORDERS):
        pair = dict(seed=seed, runs=[])
        report["pairs"].append(pair)
        raw_hash = audit.digest(audit.schedule(train, seed, steps))
        for arm in order:
            d = arm == "D"
            width = audit.GROUP if d else 1
            checks = [
                dict(
                    step=i * 80,
                    nll=3.0 - i / 8,
                    seconds=(i + 1) * (0.125 if d else 0.25),
                    steps_min=i * 80,
                    steps_max=i * 80,
                )
                for i in range(steps // 80 + 1)
            ]
            final = audit.digest(f"{seed}-final".encode())
            row = dict(
                arm=arm,
                batches_sha256=raw_hash,
                consumed_sha256=raw_hash,
                initial_sha256=audit.digest(str(seed).encode()),
                final_sha256=final,
                reload_sha256=final,
                checkpoint_sha256=audit.digest(final.encode()),
                losses=[3.0 - i / steps for i in range(steps)],
                initial_nll=3.0,
                val_nll=checks[-1]["nll"],
                reload_nll=checks[-1]["nll"],
                checks=checks,
                target=audit.targets(checks)["2.0"],
                targets=audit.targets(checks),
                complete_seconds=3 if d else 6,
                peak_bytes=2**20,
                checkpoint_seconds=0.1,
                start_mj=energy,
                end_mj=energy + (750000 if d else 1000000),
                parameters=base.PARAMS,
                trainable=base.TENSORS,
                gradients=base.TENSORS,
                changed=base.TENSORS,
                steps_min=steps,
                steps_max=steps,
                game_start=False,
                game_end=False,
                moments_sha256=audit.digest(b"moments"),
                moment_pairs=base.TENSORS,
                replays=(steps - 5) // width,
                eager_updates=5,
                updates_per_replay=width,
                pre_capture_steps=[5, 5],
                post_capture_steps=[5, 5],
                capture_seconds=0.01,
            )
            pair["runs"].append(row)
            energy = row["end_mj"] + 1
    return report


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fixture()

    def test_paired_units_and_first_hits(self):
        result = audit.verify(self.data)
        self.assertEqual(result["targets"]["2.0"]["baseline_seconds"], 2.25)
        self.assertEqual(result["targets"]["2.5"]["optimized_seconds"], 0.625)
        self.assertEqual(result["targets"]["2.5"]["speedup"], 2)
        self.assertEqual(result["speedup"], 2)
        self.assertEqual(result["optimized_j"], 750)
        self.assertEqual(result["energy_saving_pct"], 25)
        self.assertEqual(result["identical_finals"], 4)
        self.assertEqual(result["tokens"], 1310720)

    def test_extension_preserves_prefix_and_adds_fresh_samples(self):
        result = audit.verify(fixture(1280))
        self.assertEqual(result["tokens"], 2621440)
        self.assertEqual(result["optimized_improvement_after_640"], 1)
        train, _, _ = audit.base.corpus()
        old = audit.base.sample(train, 2401)
        extended = audit.schedule(train, 2401, 1280)
        self.assertEqual(extended[: len(old)], old)
        self.assertNotEqual(extended[len(old) :], old)

    def test_unmodified_historical_comparator(self):
        report = json.loads(
            (audit.ROOT / "studies/context24/results/graph.json").read_text(encoding="utf-8")
        )
        train, _, _ = audit.base.corpus()
        for pair in report["pairs"]:
            row = next(r for r in pair["runs"] if r["arm"] == "C")
            row.update(targets=audit.targets(row["checks"]), updates_per_replay=1)
            audit.audit_run(row, 640, audit.digest(audit.schedule(train, pair["seed"], 640)), 0)

    def test_preserve_missed_target_and_adverse_result(self):
        data = deepcopy(self.data)
        row = data["pairs"][0]["runs"][1]
        row["checks"][-1]["nll"] = 2.1
        row["targets"]["2.0"] = row["target"] = None
        row.update(val_nll=2.1, reload_nll=2.1, final_sha256="a" * 64, reload_sha256="a" * 64)
        result = audit.verify(data)
        self.assertEqual(result["targets"]["2.0"]["matched_hits"], 3)
        self.assertIsNone(result["targets"]["2.0"]["speedup"])
        self.assertIsNone(result["targets"]["2.0"]["optimized_seconds"])
        self.assertEqual(result["targets"]["2.5"]["matched_hits"], 4)
        self.assertFalse(result["quality_pass"])
        self.assertEqual(result["identical_finals"], 3)

    def test_tampering(self):
        for key, value in (
            ("losses", [1.0] * 640),
            ("steps_min", 639),
            ("steps_max", 641),
            ("end_mj", 1),
            ("changed", 51),
            ("gradients", 52),
            ("complete_seconds", float("nan")),
            ("reload_nll", 2.1),
            ("reload_sha256", "0" * 64),
            ("batches_sha256", "1" * 64),
            ("initial_sha256", "2" * 64),
            ("arm", "C"),
            ("targets", {}),
            ("replays", 126),
            ("updates_per_replay", 1),
            ("moment_pairs", 52),
            ("pre_capture_steps", [4, 5]),
            ("post_capture_steps", [6, 6]),
            ("capture_seconds", 0),
            ("consumed_sha256", "c" * 64),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["pairs"][0]["runs"][1][key] = value
                with self.assertRaises(ValueError):
                    audit.verify(data)

    def test_reject_stale_loss_in_one_slot(self):
        data = deepcopy(self.data)
        row = data["pairs"][0]["runs"][1]
        row["losses"][8::5] = [1.0] * 127
        with self.assertRaisesRegex(ValueError, "constant replay slot"):
            audit.verify(data)


@unittest.skipUnless(os.environ.get("X288_TRAIN_CPU_TEST") == "1", "optional BF16 CPU test")
class Model(unittest.TestCase):
    def test_five_independent_updates_and_reload(self):
        if __package__:
            from . import training24 as train
        else:
            import training24 as train
        torch = train.torch
        torch.set_num_threads(1)
        torch.random.default_generator.manual_seed(2401)
        c = train.Decoder()
        torch.random.default_generator.manual_seed(2401)
        d = train.GroupDecoder()
        before = train.snapshot(c)
        self.assertEqual(train.fingerprint(before), train.fingerprint(train.snapshot(d)))
        x = torch.randint(0, 256, (5, 1, 17))
        self.assertEqual(train.evaluate(c, x[0]), train.evaluate(d, x[0]))
        opt = train.prior.optimizer(d, True)
        previous = torch.backends.mkldnn.enabled
        try:
            # Some CPU oneDNN builds lack BF16 backward. Exercise native CPU operations.
            torch.backends.mkldnn.enabled = False
            with torch.autocast("cpu", dtype=torch.bfloat16, cache_enabled=False):
                losses = train.update_group(d, opt, x)
        finally:
            torch.backends.mkldnn.enabled = previous
        self.assertTrue(torch.isfinite(losses).all())
        self.assertEqual(len(set(losses.tolist())), 5)
        after = train.snapshot(d)
        stats = train.coverage(d, opt, before, after)
        self.assertEqual(train.prior.step_range(d, opt), [5, 5])
        self.assertEqual(train.prior.moments(d, opt)["moment_pairs"], 53)
        self.assertEqual(stats["gradients"], 53)
        self.assertEqual(stats["changed"], 53)
        self.assertTrue(all(p.dtype == torch.float32 for p in d.parameters()))
        with tempfile.TemporaryDirectory() as tmp:
            restored = train.checkpoint(after, Path(tmp) / "d.pt", x[0])
            self.assertEqual(restored["reload_sha256"], train.fingerprint(after))
            self.assertEqual(restored["reload_nll"], train.evaluate(d, x[0]))


if __name__ == "__main__":
    unittest.main()
