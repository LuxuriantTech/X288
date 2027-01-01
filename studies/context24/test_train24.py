"""Run without PyTorch for evidence tests. Set X288_TRAIN_CPU_TEST=1 for the model check."""

from copy import deepcopy
import os
from pathlib import Path
import sys
import unittest

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studies.context24 import train_audit as audit


def fixture():
    train, val, manifest = audit.corpus()
    report = dict(
        schema="x288-training-24",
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
    )
    energy = 100
    for seed, order in zip(audit.SEEDS, audit.ORDERS):
        pair = dict(seed=seed, runs=[])
        report["pairs"].append(pair)
        for arm in order:
            final = audit.digest(f"{seed}-{arm}".encode())
            fast = arm == "B"
            row = dict(
                arm=arm,
                batches_sha256=audit.digest(audit.sample(train, seed)),
                initial_sha256=audit.digest(str(seed).encode()),
                final_sha256=final,
                reload_sha256=final,
                checkpoint_sha256=audit.digest(final.encode()),
                losses=[3.0] * audit.STEPS,
                initial_nll=5.0,
                val_nll=2.0,
                reload_nll=2.0,
                seconds=3 if fast else 6,
                complete_seconds=9,
                peak_bytes=2**20,
                start_mj=energy,
                end_mj=energy + (750000 if fast else 1000000),
                start_c=45,
                end_c=50,
                checkpoint_seconds=0.1,
                validation_seconds=0.1,
                parameters=audit.PARAMS,
                trainable=audit.TENSORS,
                gradients=audit.TENSORS,
                changed=audit.TENSORS,
                steps_min=audit.STEPS,
                steps_max=audit.STEPS,
            )
            pair["runs"].append(row)
            energy = row["end_mj"] + 1
    return report


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fixture()

    def test_paired_units(self):
        outcome = audit.verify(self.data)
        self.assertEqual(outcome["speedup"], 2)
        self.assertEqual(outcome["energy_saving_pct"], 25)
        self.assertEqual(outcome["tokens"], 1310720)
        self.assertEqual(outcome["baseline_j_per_ktok"], 1000000 / 1310720)
        self.assertTrue(outcome["quality_pass"])

    def test_adverse_result_survives(self):
        data = deepcopy(self.data)
        b = data["pairs"][1]["runs"][0]
        b["val_nll"] = b["reload_nll"] = 2.06
        b["seconds"] = 7
        out = audit.verify(data)
        self.assertEqual(out["speed_wins"], 3)
        self.assertFalse(out["quality_pass"])

    def test_reject_tampering(self):
        for key, value in (
            ("losses", [2] * 639),
            ("steps_min", 638),
            ("steps_max", 641),
            ("end_mj", 1),
            ("changed", 51),
            ("gradients", 52),
            ("seconds", float("nan")),
            ("reload_nll", 2.1),
            ("reload_sha256", "0" * 64),
            ("batches_sha256", "1" * 64),
            ("initial_sha256", "2" * 64),
            ("arm", "B"),
        ):
            with self.subTest(key=key):
                data = deepcopy(self.data)
                data["pairs"][0]["runs"][0][key] = value
                with self.assertRaises(ValueError):
                    audit.verify(data)

    def test_corpus(self):
        train, val, manifest = audit.corpus()
        self.assertFalse(set(audit.TRAIN) & set(audit.VALID))
        self.assertEqual(
            audit.digest(audit.json.dumps(manifest, sort_keys=True).encode()),
            "af699ecf21f5ad087958b75890383df5d980670f6767845c4c0d722abf83260c",
        )
        for i in range(0, len(val), 257):
            self.assertFalse(any(val[i : i + 257] in doc for doc in train))


@unittest.skipUnless(os.environ.get("X288_TRAIN_CPU_TEST") == "1", "optional CPU PyTorch smoke")
class Model(unittest.TestCase):
    def test_step_causal_mask_and_reload(self):
        import tempfile

        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import train24 as train

        torch = train.torch
        torch.set_num_threads(1)
        torch.random.default_generator.manual_seed(7)
        data = torch.randint(0, 256, (2, 33))
        changed = data.clone()
        changed[:, 16:] = (changed[:, 16:] + 1) % 256
        with tempfile.TemporaryDirectory() as tmp:
            for fast in (False, True):
                model = train.Decoder()
                with torch.no_grad():
                    logits = model(data, fast)
                    torch.testing.assert_close(
                        logits[:, :16], model(changed, fast)[:, :16], atol=0, rtol=0
                    )
                    torch.testing.assert_close(logits, model(data, not fast), atol=1e-5, rtol=1e-5)
                before = train.snapshot(model)
                opt = train.optimizer(model, fast)
                train.update(model, opt, data, fast)
                after = train.snapshot(model)
                result = train.coverage(model, opt, before, after)
                self.assertEqual(result["parameters"], audit.PARAMS)
                for key in ("changed", "trainable", "gradients"):
                    self.assertEqual(result[key], audit.TENSORS)
                self.assertEqual(result["steps_min"], 1)
                restored = train.checkpoint(after, Path(tmp) / "smoke.pt", data)
                self.assertEqual(restored["reload_sha256"], train.fingerprint(after))
                self.assertEqual(restored["reload_nll"], train.evaluate(model, data))


if __name__ == "__main__":
    unittest.main()
