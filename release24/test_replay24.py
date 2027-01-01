"""Exercise the audit using historical IDs and synthetic clocks, without a GPU."""

import json
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import replay24 as audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import replay24 as audit


def specimen(name):
    """Reuse only frozen prompts, scalar controls and archived nova decisions."""
    data = audit.read(audit.STUDY / "results" / (name + ".json"))
    if name == "source":
        data["inputs_sha256"] = audit.CODE_INPUTS
        base = audit.read(audit.STUDY / "results" / "inference.json")
        for key in ("engine_bytes", "weight_bytes", "cache_matrices"):
            data[key] = base[key]
    data["optimizer"] = dict(
        test=1,
        source_sha256=sha256(audit.prefill24.source()).hexdigest(),
        restore_calls=1,
        fused_stores=1,
        extra_weight_bytes=0,
        tail_enabled=False,
        tail_plans=0,
        tail_rows=audit.prefill24._Tail.rows,
    )
    decisions = {
        key: row["trace"]
        for w in data["windows"]
        if w["method"] == "nova"
        for key, row in zip(w["order"], w["responses"], strict=True)
    }
    for i, w in enumerate(data["windows"]):
        arm = audit.SLOTS[w["method"]]
        baseline = arm == "nova"
        ttft = 60 if baseline else (48 if w["target"] == 128 else 66)
        start = (100_000 if name == "source" else 10_000) + 200 * i
        w.update(
            method=arm,
            game_start=False,
            game_end=False,
            game_running=False,
            start_mj=start,
            end_mj=start + (100 if baseline else 105),
            wall_ns=(120000 if baseline else 115000) * len(w["order"]),
            responses=[
                dict(
                    ids=data["scalar"][k]["ids"].copy(),
                    trace=decisions[k],
                    prefill_us=ttft,
                    decode_us=40,
                    wall_us=ttft + 45,
                )
                for k in w["order"]
            ],
        )
    return data


class Replay(unittest.TestCase):
    def setUp(self):
        self.primary = specimen("inference")
        self.source = specimen("source")

    def test_paired_statistics(self):
        with patch.object(audit, "RESAMPLES", 100):
            summary = audit.verify(self.primary, self.source)
        self.assertEqual(json.loads(json.dumps(summary, allow_nan=False)), summary)
        coverage = summary["coverage"]
        self.assertEqual(coverage["windows"], 40)
        self.assertEqual(coverage["scalar_requests"], 80)
        self.assertEqual(coverage["requests"], 576)
        self.assertEqual(coverage["families"], 24)
        self.assertEqual(coverage["groups"]["source"]["requests"], 64)
        for group, n, pooled in (("inference", 16, 2.5), ("source", 8, -5)):
            summary_group = summary[group]
            by_length = summary_group["lengths"]
            short = by_length["128"]
            delta = short["delta"]
            self.assertEqual(delta["ttft_wins"], n)
            self.assertEqual(delta["wins"], 0)
            self.assertEqual(delta["decode_ci95"], [0, 0])
            self.assertEqual(delta["calls_pct"], 0)
            self.assertAlmostEqual(delta["ttft_pct"], -20)
            self.assertAlmostEqual(delta["request_pct"], 100 * (105 / 93 - 1))
            self.assertAlmostEqual(delta["e2e_pct"], 100 * (120 / 115 - 1))
            self.assertAlmostEqual(delta["energy_pct"], 5)
            self.assertAlmostEqual(delta["ttft_drop3_pct"], -20)
            self.assertAlmostEqual(short["methods"]["v24"]["p95_ttft_ms"], 0.048)
            long = by_length["2048"]["delta"]
            self.assertEqual(long["ttft_wins"], 0)
            self.assertIsNone(long["ttft_top3_share_pct"])
            self.assertAlmostEqual(long["ttft_vs128_pp"], 30)
            for x in long["ttft_vs128_ci95_pp"]:
                self.assertAlmostEqual(x, 30)
            pool = summary_group["pooled"]
            self.assertAlmostEqual(pool["delta"]["ttft_pct"], pooled)
            self.assertEqual(pool["methods"]["nova"]["requests"], summary_group["requests"] // 2)
            self.assertEqual(
                pool["methods"]["v24"]["dispatches"],
                sum(r["methods"]["v24"]["dispatches"] for r in by_length.values()),
            )

    def test_corrupted_primary(self):
        for label, change in (
            ("model", lambda r: r.update(revision="other")),
            ("case", lambda r: r["cases"][0].update(prompt="altered")),
            ("prefix", lambda r: next(iter(r["prefixes"].values())).pop()),
            ("scalar", lambda r: next(iter(r["scalar"].values()))["ids"].pop()),
            ("arm", lambda r: r["windows"][0].update(method="v24")),
            ("round", lambda r: r["windows"][0].update(round=False)),
            ("order", lambda r: r["windows"][0]["order"].reverse()),
            ("monitor", lambda r: r.update(game_monitor=False)),
            ("activity", lambda r: r["windows"][0].update(game_start=True, game_running=True)),
            ("boundary", lambda r: r["windows"][0].update(game_end=True)),
            ("energy", lambda r: r["windows"][1].update(start_mj=101)),
            ("nan", lambda r: r["windows"][0]["responses"][0].update(prefill_us=float("nan"))),
            ("clock", lambda r: r["windows"][0]["responses"][0].update(wall_us=99.999)),
            ("window", lambda r: r["windows"][0].update(wall_ns=1679999)),
            ("trace", lambda r: r["windows"][0]["responses"][0].update(trace=[])),
            ("id", lambda r: r["windows"][0]["responses"][0]["ids"].pop()),
            ("optimizer", lambda r: r.update(optimizer={})),
            ("kernel", lambda r: r["optimizer"].update(source_sha256="changed")),
            ("restoration", lambda r: r["optimizer"].update(restore_calls=False)),
            ("extra weights", lambda r: r["optimizer"].update(extra_weight_bytes=1)),
            ("tail flags", lambda r: r["optimizer"].update(tail_enabled=True)),
        ):
            with self.subTest(label=label):
                raw = specimen("inference")
                change(raw)
                with self.assertRaises(ValueError):
                    audit.validate(raw, "inference", 0)

    def test_draws_preserve_families_across_lengths(self):
        names = sorted({q["family"] for q in self.primary["cases"]})
        # A family-specific offset applies at both lengths. Its contribution
        # must cancel in a paired comparison between the two lengths.
        for w in self.primary["windows"]:
            if w["method"] == "v24":
                for key, row in zip(w["order"], w["responses"], strict=True):
                    offset = -6 if key.rsplit("-", 1)[0] in names[:4] else 0
                    row["prefill_us"] += offset
                    row["wall_us"] += offset
        with patch.object(audit, "RESAMPLES", 200):
            entry = audit.verify(self.primary, self.source)["inference"]["lengths"]["2048"]
        delta = entry["delta"]
        lo, hi = delta["ttft_ci95"]
        self.assertLess(lo, hi)
        for endpoint in delta["ttft_vs128_ci95_pp"]:
            self.assertAlmostEqual(endpoint, 30)
        self.assertEqual(delta["ttft_dropped"], names[:3])

    def test_corrupted_source(self):
        for label, change in (
            ("clock reset", lambda r: r["windows"][0].update(start_mj=1)),
            ("source inputs", lambda r: r.update(inputs_sha256=self.primary["inputs_sha256"])),
            ("method", lambda r: r["windows"][0].update(method="vector")),
            ("missing window", lambda r: r["windows"].pop()),
        ):
            with self.subTest(label=label):
                raw = specimen("source")
                change(raw)
                with self.assertRaises(ValueError):
                    audit.validate(raw, "source", self.primary["windows"][-1]["end_mj"])

    def test_mixed_runtime(self):
        self.source["optimizer"]["test"] = True
        with self.assertRaisesRegex(ValueError, "Runtime mismatch"):
            audit.verify(self.primary, self.source)


if __name__ == "__main__":
    unittest.main()
