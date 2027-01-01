"""Synthetic timing and tamper checks for the CPU-only context audit."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studies.context24 import analysis24 as audit


def inputs():
    cases = [
        dict(id=f"f{j:02}-{n}", target=n, family=f"f{j:02}", category="test", prompt=str(j))
        for j in range(16)
        for n in audit.TARGETS
    ]
    return dict(cases=cases, prefixes={q["id"]: [151644] + [10] * (q["target"] - 1) for q in cases})


def schedule(cases):
    for i in range(4):
        for n in audit.TARGETS:
            order = [q["id"] for q in cases if q["target"] == n]
            for arm in audit.ARMS[:: 1 if i % 2 == 0 else -1]:
                yield n, i, arm, order.copy()


def specimen():
    def row(arm, k):
        width = 1 if arm == "scalar" else 4
        stop = k == "f00-2048"
        decode = 0 if stop else 10 if arm == "nova" else 12
        return dict(
            ids=[151645] if stop else [20, 151645],
            trace=[] if stop else [[width, 1, 0]],
            prefill_us=5,
            decode_us=decode,
            wall_us=6 + decode,
        )

    data = inputs()
    data.update(
        audit.IDENTITY,
        device="fixture",
        driver="fixture",
        cache_bytes=0,
        windows=[],
        cache_matrices=0,
        weight_bytes=1024,
        engine_bytes=2048,
        game_monitor=True,
        inputs_sha256="fixture",
        scalar={key: row("scalar", key) for key in data["prefixes"]},
    )
    for n, i, arm, order in schedule(data["cases"]):
        start = (len(data["windows"]) + 1) * 100
        data["windows"].append(
            dict(
                target=n,
                round=i,
                method=arm,
                order=order,
                temperatures_c=[42, 44],
                start_mj=start,
                end_mj=start + (32 if arm == "vector" else 24),
                wall_ns=320000 if arm == "vector" else 300000,
                game_running=i == 0,
                game_start=i == 0,
                game_end=False,
                responses=[row(arm, key) for key in order],
            )
        )
    return data


class Context(unittest.TestCase):
    def setUp(self):
        # Keep test inputs independent of the measured tokens and timings.
        import studies.context24 as package

        mock = patch.object(package, "bench24", create=True)
        bench = mock.start()
        self.addCleanup(mock.stop)
        bench.load_inputs = inputs
        bench.INPUT_HASH = "fixture"
        bench.schedule = schedule
        self.raw = specimen()

    def test_denominators(self):
        result = audit.verify(self.raw)
        self.assertEqual((result["requests"], result["matched_ids"]), (512, 1016))
        self.assertEqual(result["game_windows"], 8)
        entry = result["lengths"]["128"]
        self.assertEqual((entry["eos"], entry["tokens"], entry["decode_ids"]), (16, 32, 16))
        vector = entry["methods"]["vector"]
        self.assertEqual(vector["dispatches"], 16)
        self.assertEqual(vector["ttft_ms"], 0.005)
        self.assertEqual(vector["p95_wall_ms"], 0.018)
        self.assertEqual(vector["e2e_tps"], 100000)
        self.assertEqual(vector["j_per_id"], 0.001)
        self.assertAlmostEqual(vector["decode_tps"], 1e6 / 12)
        delta = entry["delta"]
        self.assertEqual(delta["wins"], 16)
        self.assertEqual(delta["top3_share_pct"], 18.75)
        self.assertAlmostEqual(delta["drop3_pct"], 20)
        self.assertAlmostEqual(delta["energy_pct"], -25)
        self.assertAlmostEqual(delta["request_pct"], 12.5)
        self.assertAlmostEqual(delta["e2e_pct"], 100 / 15)
        for endpoint in delta["decode_ci95"]:
            self.assertAlmostEqual(endpoint, 20)
        long = result["lengths"]["2048"]
        self.assertEqual(long["changed_lengths"], 1)
        self.assertEqual(long["changed_outputs"], 1)
        self.assertIsNone(long["tasks"][0]["decode_pct"])
        self.assertEqual(long["delta"]["vs128_ci95_pp"], [0, 0])

    def test_signed_concentration(self):
        for w in self.raw["windows"]:
            if w["method"] == "nova":
                w["responses"][-1].update(decode_us=38, wall_us=44)
        with patch.object(audit, "RESAMPLES", 100):
            entry = audit.verify(self.raw)["lengths"]["128"]
        self.assertEqual(entry["delta"]["top3_share_pct"], 150)
        self.assertLess(entry["delta"]["drop3_pct"], 0)
        self.assertEqual(entry["delta"]["dropped"], ["f00", "f01", "f02"])
        self.assertLess(entry["delta"]["decode_ci95"][0], 0)

    def test_reject_tampering(self):
        for label, change in (
            ("model", lambda r: r.update(revision="other")),
            ("digest", lambda r: r.update(inputs_sha256="other")),
            ("cache", lambda r: r.update(cache_matrices=1)),
            ("shape", lambda r: r["prefixes"]["f00-128"].pop()),
            ("prompt", lambda r: r["cases"][0].update(prompt="altered")),
            ("scalar trace", lambda r: r["scalar"]["f00-128"].update(trace=[])),
            ("window count", lambda r: r["windows"].pop()),
            ("overlap", lambda r: r["windows"][1].update(start_mj=110)),
            ("counter", lambda r: r["windows"][0].update(end_mj=100)),
            ("order", lambda r: r["windows"][0]["order"].reverse()),
            ("round", lambda r: r["windows"][0].update(round=False)),
            ("game", lambda r: r["windows"][0].update(game_running=1)),
            ("monitor", lambda r: r["windows"][0].update(game_start=False)),
            ("duration", lambda r: r["windows"][0].update(wall_ns=287999)),
            ("trace", lambda r: r["windows"][-1]["responses"][-1].update(trace=[[4, 1, 1]])),
            ("nonfinite", lambda r: r["windows"][0]["responses"][0].update(wall_us=float("inf"))),
            ("clock", lambda r: r["windows"][0]["responses"][0].update(wall_us=16.999)),
            ("parity", lambda r: r["windows"][0]["responses"][0].update(ids=[21, 151645])),
            ("stop", lambda r: r["scalar"]["f00-128"].update(ids=[20, 21])),
        ):
            with self.subTest(label=label):
                raw = deepcopy(self.raw)
                change(raw)
                with self.assertRaises(ValueError):
                    audit.verify(raw)


if __name__ == "__main__":
    unittest.main()
