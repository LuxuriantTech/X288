"""Exercise the v2.5 audit with historical token traces and synthetic clocks."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import replay25 as audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import replay25 as audit


def calibration(device):
    decoder = audit.decode25
    digest = sha256(b"test data").hexdigest()
    cases = []
    for n, splits in decoder.GEOMETRIES:
        for width in decoder.WIDTHS:
            cases.append(
                dict(
                    n=n,
                    splits=splits,
                    width=width,
                    base_cache=digest,
                    direct_cache=digest,
                    digests={k: digest for k in decoder.PLANS},
                    timings_us={
                        k: [10 if k == "original" else 9] * decoder.REPEATS for k in decoder.PLANS
                    },
                    selected="group2",
                )
            )
    return dict(
        device=device,
        capacity=decoder.CAPACITY,
        repeats=decoder.REPEATS,
        source_sha256=sha256(decoder.source()).hexdigest(),
        cases=cases,
    )


def specimen():
    history = {g: audit.historical(g) for g in audit.HISTORY}
    inputs = audit.spec.inputs()
    previous = history["long"]
    raw = {k: v for k, v in previous.items() if k not in ("inputs_sha256", "windows", "scalar")}
    base = dict(previous["optimizer"], restore_calls=532, fused_stores=144, tail_plans=4)
    candidate = dict(
        base,
        fast=True,
        fast_source_sha256=sha256(audit.prefill25.source()).hexdigest(),
        free_before_bytes=5 << 30,
        reserve_bytes=2 << 30,
        budget_bytes=2 << 30,
        base_matrices=11,
        extra_matrices=24,
        extra_weight_bytes=2 << 30,
        head_calls=144,
        activation_calls=144,
        restore_calls=436,
    )
    raw.update(
        seed=audit.spec.SEED,
        optimizer=dict(v24=base, v25=candidate),
        windows=[],
        decode=calibration(raw["device"]),
        setup_seconds=dict(v24=1.5, v25=2.5),
        scalar={k: history[g]["scalar"][k] for g in inputs for k in inputs[g]},
    )
    traces = {
        key: row["trace"]
        for h in history.values()
        for w in h["windows"]
        if w["method"] == "v24"
        for key, row in zip(w["order"], w["responses"], strict=True)
    }
    for i, (g, n, r, arm, order) in enumerate(audit.spec.schedule()):
        control = arm == "v24"
        ttft = 50 if control else (55 if n == 8192 else 40)
        start = 10_000 + i * 100
        raw["windows"].append(
            dict(
                group=g,
                target=n,
                round=r,
                method=arm,
                order=list(order),
                start_mj=start,
                end_mj=start + (80 if control else 76),
                game_start=False,
                game_end=False,
                game_running=False,
                temperatures_c=[52, 53],
                wall_ns=(110000 if control else 105000) * len(order),
                responses=[
                    dict(
                        ids=raw["scalar"][k]["ids"].copy(),
                        trace=traces[k],
                        prefill_us=ttft,
                        decode_us=40,
                        wall_us=ttft + 45,
                    )
                    for k in order
                ],
            )
        )
    return raw


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = specimen()

    def test_denominators(self):
        with patch.object(audit, "RESAMPLES", 100):
            result = audit.verify(self.raw)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(result["runtime"]["decode"]["1024-2"], "group2")
        self.assertNotIn("cases", result["runtime"]["decode"])
        counts = result["coverage"]
        self.assertEqual(
            (counts["families"], counts["scalar_requests"], counts["windows"]), (30, 52, 20)
        )
        self.assertEqual((counts["requests"], counts["matched_ids"]), (208, 208 * 48))
        self.assertEqual(result["source"]["pooled"], result["source"]["lengths"]["2048"])
        entry = result["structured"]["lengths"]["1024"]
        self.assertEqual(len(entry["rounds"]), 2)
        self.assertEqual(entry["methods"]["v24"]["requests"], 32)
        self.assertEqual(entry["methods"]["v25"]["ttft_ms"], 0.040)
        self.assertEqual(entry["methods"]["v24"]["decode_ids"], 32 * 47)
        d = entry["delta"]
        self.assertAlmostEqual(d["ttft_pct"], -20)
        self.assertAlmostEqual(d["request_pct"], 100 * (95 / 85 - 1))
        self.assertAlmostEqual(d["e2e_pct"], 100 * (110 / 105 - 1))
        self.assertAlmostEqual(d["energy_pct"], -5)
        self.assertEqual(d["decode_ci95"], [0, 0])
        self.assertEqual(d["ttft_wins"], 16)
        self.assertAlmostEqual(result["long"]["pooled"]["delta"]["ttft_pct"], -5)
        long = result["long"]["lengths"]["8192"]["delta"]
        self.assertEqual(long["ttft_wins"], 0)
        self.assertAlmostEqual(long["ttft_drop3_pct"], 10)
        self.assertIsNone(long["ttft_top3_share_pct"])
        for x in long["ttft_vs4096_ci95_pp"]:
            self.assertAlmostEqual(x, 30)

    def test_family_pairing(self):
        raw = deepcopy(self.raw)
        for w in raw["windows"]:
            if w["method"] == "v25" and w["group"] == "structured":
                for key, row in zip(w["order"], w["responses"], strict=True):
                    if key == min(w["order"]):
                        row["prefill_us"] -= 10
        with patch.object(audit, "RESAMPLES", 200):
            result = audit.verify(raw)
        delta = result["structured"]["lengths"]["2048"]["delta"]
        self.assertLess(*delta["ttft_ci95"])
        self.assertEqual(delta["ttft_vs1024_ci95_pp"], [0, 0])

    def test_reject_runtime(self):
        for label, change in (
            ("model", lambda r: r.update(revision="wrong")),
            ("context", lambda r: r.update(capacity=2320)),
            ("budget", lambda r: r.update(limit=47)),
            ("monitor", lambda r: r.update(game_monitor=False)),
            ("setup", lambda r: r["setup_seconds"].update(v25=-1)),
            ("seed", lambda r: r.update(seed=1)),
            ("cache", lambda r: r.update(cache_bytes=100)),
            ("baseline", lambda r: r["optimizer"]["v24"].update(tail_enabled=1)),
            ("source", lambda r: r["optimizer"]["v25"].update(fast_source_sha256="changed")),
            ("graphs", lambda r: r["optimizer"]["v25"].update(head_calls=143)),
            ("memory", lambda r: r["optimizer"]["v25"].update(extra_weight_bytes=0)),
            ("free", lambda r: r["optimizer"]["v25"].update(free_before_bytes=2 << 30)),
            ("calibration board", lambda r: r["decode"].update(device="another")),
            ("calibration source", lambda r: r["decode"].update(source_sha256="changed")),
            ("calibration result", lambda r: r["decode"]["cases"][0].update(selected="original")),
            ("attention output", lambda r: r["decode"]["cases"][0]["digests"].update(group2="bad")),
        ):
            with self.subTest(label=label):
                raw = deepcopy(self.raw)
                change(raw)
                with self.assertRaises(ValueError):
                    audit.runtime(raw)

    def test_reserved_headroom(self):
        raw = deepcopy(self.raw)
        candidate = raw["optimizer"]["v25"]
        candidate.update(
            fast=False,
            fast_source_sha256=None,
            head_calls=0,
            activation_calls=0,
            free_before_bytes=2 << 30,
            extra_matrices=0,
            extra_weight_bytes=0,
            restore_calls=532,
        )
        audit.runtime(raw)
        # Only the next 32 MiB attention projection can fit this 47 MiB margin.
        candidate.update(
            free_before_bytes=(2 << 30) + (47 << 20),
            extra_matrices=1,
            extra_weight_bytes=32 << 20,
            restore_calls=528,
        )
        audit.runtime(raw)
        candidate.update(extra_weight_bytes=47 << 20)
        with self.assertRaises(ValueError):
            audit.runtime(raw)

    def test_reject_measurements(self):
        cohorts = audit.controls(self.raw)
        for label, change in (
            ("cohort", lambda r: r["windows"][0].update(group="source")),
            ("count", lambda r: r["windows"].pop()),
            ("order", lambda r: r["windows"][0]["order"].reverse()),
            ("arm", lambda r: r["windows"][0].update(method="v25")),
            ("round", lambda r: r["windows"][0].update(round=False)),
            ("game", lambda r: r["windows"][0].update(game_start=True)),
            ("cross-group counter", lambda r: r["windows"][2].update(start_mj=10101)),
            ("window", lambda r: r["windows"][0].update(wall_ns=1519999)),
            ("trace", lambda r: r["windows"][0]["responses"][0].update(trace=[])),
            ("timing", lambda r: r["windows"][0]["responses"][0].update(wall_us=89.999)),
            ("nan", lambda r: r["windows"][0]["responses"][0].update(decode_us=float("nan"))),
            ("output", lambda r: r["windows"][0]["responses"][0]["ids"].pop()),
        ):
            with self.subTest(label=label):
                raw = deepcopy(self.raw)
                change(raw)
                with self.assertRaises(ValueError):
                    audit.validate_windows(raw, cohorts)

    def test_changed_scalar(self):
        raw = deepcopy(self.raw)
        next(iter(raw["scalar"].values()))["ids"][0] = 151645
        with self.assertRaisesRegex(ValueError, "Historical drift"):
            audit.controls(raw)


if __name__ == "__main__":
    unittest.main()
