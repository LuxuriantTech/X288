"""Synthetic and tamper tests for the separate graph experiment, no PyTorch needed."""

from copy import deepcopy
import unittest

if __package__:
    from . import graph_audit as audit
else:
    import graph_audit as audit


def fixture():
    base = audit.base
    train, val, manifest = base.corpus()
    report = dict(
        schema="x288-training-graph-24",
        config=audit.CONFIG.copy(),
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
    )
    energy = 100
    for seed, order in zip(base.SEEDS, audit.ORDERS):
        pair = dict(seed=seed, runs=[])
        report["pairs"].append(pair)
        raw_hash = audit.digest(base.sample(train, seed))
        for arm in order:
            c = arm == "C"
            checks = [
                dict(
                    step=i * 80,
                    nll=5.0 - 0.5 * i,
                    seconds=(i + 1) * (0.25 if c else 0.5),
                    steps_min=i * 80,
                    steps_max=i * 80,
                )
                for i in range(9)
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
                losses=[3.0 - i / 640 for i in range(640)],
                initial_nll=5.0,
                val_nll=1.0,
                reload_nll=1.0,
                checks=checks,
                target=dict(step=480, seconds=checks[6]["seconds"]),
                complete_seconds=3 if c else 6,
                peak_bytes=2**20,
                checkpoint_seconds=0.1,
                start_mj=energy,
                end_mj=energy + (750000 if c else 1000000),
                parameters=base.PARAMS,
                trainable=base.TENSORS,
                gradients=base.TENSORS,
                changed=base.TENSORS,
                steps_min=640,
                steps_max=640,
                game_start=False,
                game_end=False,
                moments_sha256=audit.digest(b"moments"),
                moment_pairs=base.TENSORS,
                replays=635 if c else 0,
                eager_updates=5 if c else 640,
                pre_capture_steps=[5, 5] if c else None,
                post_capture_steps=[5, 5] if c else None,
                capture_seconds=0.01 if c else 0,
            )
            pair["runs"].append(row)
            energy = row["end_mj"] + 1
    return report


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fixture()

    def test_inclusive_target_and_units(self):
        result = audit.verify(self.data)
        self.assertEqual(result["matched_hits"], 4)
        self.assertEqual(result["target_speedup"], 2)
        self.assertEqual(result["graph_target_seconds"], 1.75)
        self.assertEqual(result["complete_speedup"], 2)
        self.assertEqual(result["energy_saving_pct"], 25)
        self.assertEqual(result["graph_j"], 750)
        self.assertEqual(result["identical_finals"], 4)

    def test_miss_is_never_imputed(self):
        data = deepcopy(self.data)
        row = data["pairs"][0]["runs"][1]
        for c in row["checks"][6:]:
            c["nll"] = 2.01
        row.update(
            target=None,
            val_nll=2.01,
            reload_nll=2.01,
            final_sha256="a" * 64,
            reload_sha256="a" * 64,
        )
        result = audit.verify(data)
        self.assertEqual(result["matched_hits"], 3)
        self.assertEqual(result["graph_hits"], 3)
        self.assertEqual(result["target_wins"], 3)
        self.assertIsNone(result["graph_target_seconds"])
        self.assertIsNone(result["target_speedup"])
        self.assertFalse(result["quality_pass"])
        self.assertEqual(result["identical_finals"], 3)

    def test_reject_tampering(self):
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
            ("arm", "B"),
            ("target", None),
            ("target", {"step": 560, "seconds": 2.0}),
            ("replays", 634),
            ("pre_capture_steps", [4, 5]),
            ("post_capture_steps", [6, 6]),
            ("capture_seconds", 0),
            ("consumed_sha256", "c" * 64),
            ("moment_pairs", 52),
            ("game_start", True),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["pairs"][0]["runs"][1][key] = value
                with self.assertRaises(ValueError):
                    audit.verify(data)

    def test_invalid_validation_trace(self):
        for key, value in (
            ("steps_min", 78),
            ("seconds", 0.001),
            ("step", 81),
            ("nll", float("inf")),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["pairs"][0]["runs"][0]["checks"][1][key] = value
                with self.assertRaises(ValueError):
                    audit.verify(data)


if __name__ == "__main__":
    unittest.main()
