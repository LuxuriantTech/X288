"""Host-only checks of bounded cache reuse, controller metadata and idle admission."""

import copy
import ctypes as C
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import os

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import idle24 as idle
import prefix24 as q
import prefix_verify


class Admission(unittest.TestCase):
    def record(self):
        t = datetime(2027, 1, 1, tzinfo=timezone.utc)

        def stamp(i):
            return (t + timedelta(seconds=i)).isoformat()

        return dict(
            criteria=idle.CRITERIA.copy(),
            checks=30,
            interrupted=False,
            detected=False,
            preflight=[
                dict(
                    utc=stamp(i * 2),
                    busy_pct=2.0,
                    free_mib=10000.0,
                    watts=43.0,
                    celsius=37.0,
                    game=False,
                )
                for i in range(6)
            ],
            started=stamp(11),
            finished=stamp(70),
        )

    def test_idle_only(self):
        data = self.record()
        self.assertTrue(idle.check(data))
        for field, value in (
            ("game", True),
            ("busy_pct", 90.0),
            ("watts", 120.0),
            ("free_mib", 5900.0),
            ("celsius", 0.0),
            ("utc", data["preflight"][0]["utc"]),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                bad = copy.deepcopy(data)
                bad["preflight"][2][field] = value
                idle.check(bad)

    def test_busy_rejection(self):
        data = self.record()
        data["preflight"][0]["game"] = True
        with patch.object(idle, "read", return_value=data["preflight"][0]):
            with self.assertRaises(idle.Busy):
                idle.await_quiet("demo.exe")

    def test_mid_run_rejection(self):
        watcher = idle.Guard("demo.exe")
        with patch.object(idle, "competing", return_value=True):
            with self.assertRaises(idle.Busy):
                watcher.sample()
        with self.assertRaises(idle.Busy):
            watcher.poll()
        for key in ("detected", "interrupted"):
            with self.assertRaises(ValueError):
                idle.check(dict(self.record(), **{key: True}))


class DocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = prefix_verify.inputs()
        cls.first, cls.second = list(cls.bank["prefixes"].values())[:2]

    def test_question_families(self):
        self.assertEqual(self.first[: q.CUT], self.second[: q.CUT])
        self.assertNotEqual(self.first[q.CUT :], self.second[q.CUT :])
        bad = copy.deepcopy(self.bank)
        list(bad["prefixes"].values())[1][q.CUT - 1] += 1
        with self.assertRaises(ValueError):
            q.verify_inputs(bad)
        self.assertEqual(len(list(q.schedule())), 8)
        counts = {}
        for r, group, arm, order in q.schedule():
            self.assertEqual(counts.setdefault((r, group), order), order)
            self.assertEqual(len(set(order)), 16)

    def test_cache_failure_invalidation(self):
        trace = []

        def one(graph, prefix, limit, method):
            trace.append(graph)
            return dict(prefill_us=20.0, wall_us=25.0, decode_us=4.0)

        slot = q.Document("miss", "hit")
        self.assertFalse(slot.request(self.first, one)["cache_hit"])
        self.assertTrue(slot.request(self.second, one)["cache_hit"])
        with self.assertRaises(RuntimeError):
            slot.request(self.first, lambda *args: (_ for _ in ()).throw(RuntimeError("fault")))
        self.assertFalse(slot.request(self.first, one)["cache_hit"])
        bad = self.first.copy()
        bad[q.CUT - 1] += 1
        self.assertFalse(slot.request(bad, one)["cache_hit"])
        slot.clear()
        self.assertFalse(slot.request(bad, one)["cache_hit"])
        self.assertEqual(trace, ["miss", "hit", "miss", "miss", "miss"])
        with self.assertRaises(ValueError):
            slot.request(bad[:-1], one)
        bad[-1] = -1
        with self.assertRaises(ValueError):
            slot.request(bad, one)

    def test_projection_layout(self):
        class Fake:
            def __init__(self):
                self.ops = []
                self.gpu = SimpleNamespace(stream=3, call=lambda *a: self.ops.append(a))
                self.weights = {
                    4: SimpleNamespace(
                        layers=[
                            {
                                key: SimpleNamespace(rows=m, cols=k)
                                for key, m, k in (
                                    ("qkv", 6144, 4096),
                                    ("attn", 4096, 4096),
                                    ("pair", 24576, 4096),
                                    ("down", 4096, 12288),
                                )
                            }
                            for _ in range(36)
                        ]
                    )
                }

            def linear(self, ops, wt, x, y, n, vec, threads, logits=False, *, cached=False):
                ops.append(lambda: self.ops.append(("project", x.value, y.value, n)))

        for save in (True, False):
            engine = Fake()
            funcs = []
            x = C.c_void_p(0x100000000)
            y = C.c_void_p(0x200000000)
            buffer = C.c_void_p(0x300000000)
            with q.projections(engine, buffer, save):
                for layer in engine.weights[4].layers:
                    for w in layer.values():
                        engine.linear(funcs, w, x, y, q.N, 0, 256, cached=True)
            for op in funcs:
                op()
            self.assertNotIn("linear", vars(engine))
            copies = [op for op in engine.ops if op[0] == "cuMemcpyDtoDAsync_v2"]
            self.assertEqual(len(copies), 36)
            self.assertTrue(all(op[3] == 2 * 6144 * q.CUT for op in copies))
            self.assertEqual(
                copies[-1][1 if save else 2].value + copies[-1][3], buffer.value + 648 * 2**20
            )
            projected = [op for op in engine.ops if op[0] == "project"]
            self.assertEqual(len(projected), 144)
            self.assertEqual({op[3] for op in projected}, {q.N if save else q.N - q.CUT})
            if not save:
                self.assertEqual(
                    projected[0][1:3], (x.value + 2 * 4096 * q.CUT, y.value + 2 * 6144 * q.CUT)
                )
                self.assertEqual(sum(op[0] == "cuMemsetD8Async" for op in engine.ops), 108)

    @unittest.skipUnless(os.environ.get("X288_TOKENIZER_JSON"), "Use the frozen Qwen3 tokenizer")
    def test_actual_tokenizer(self):
        from tokenizers import Tokenizer

        tok = Tokenizer.from_file(os.environ["X288_TOKENIZER_JSON"])
        self.assertEqual(q.build(tok), self.bank)
        import long24

        self.assertEqual(long24.build(tok), long24.frozen())


if __name__ == "__main__":
    unittest.main()
