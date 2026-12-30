"""Regression checks for the serving profiles, cache, paired tests and saved evidence."""

from copy import deepcopy
from collections import Counter
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from audit import read
import audit23
import cache23
import campaign23
from test_bank import wide, live, Engine, Route


class Campaign(unittest.TestCase):
    def test_long_requests(self):
        import long23

        planned = list(long23.schedule())
        keys = [q["id"] for q in long23.questions()]
        self.assertEqual(len(keys), 12)
        self.assertEqual(Counter(k[0] for k in keys), {"M": 4, "C": 4, "D": 4})
        self.assertEqual([w[1] for w in planned], ["vector", "nova", "nova", "vector"])
        self.assertEqual(planned[0][2], planned[1][2])
        self.assertEqual(planned[2][2], planned[3][2])
        self.assertTrue(all(sorted(k) == sorted(keys) for _, _, k in planned))
        self.assertEqual(long23.LIMIT, 256)

    def test_loopback_handoff(self):
        import long23, probe21, serve, threading

        owner = threading.get_ident()

        class Local:
            def complete(self, messages, limit, *, math=False):
                if threading.get_ident() != owner:
                    raise RuntimeError("CUDA context used on a different thread")
                return dict(
                    text="48" if math else "Brussels",
                    prompt_tokens=15,
                    completion_tokens=1 if limit == 1 else 2,
                    finish_reason="length" if limit == 1 else "stop",
                )

        with patch.object(serve, "MODEL", "x288-qwen3-8b"):
            row = long23.loopback(Local())
        self.assertEqual(probe21.check(row, "8B"), 6)
        with self.assertRaises(ValueError):
            probe21.check(row, "0.6B")

    def test_draft_guards(self):
        import probe_project23

        info = probe_project23.dispatch_check()
        self.assertEqual(
            info,
            dict(
                count=1536,
                overrides=384,
                sha256="e3046a714d76a76f1450c7412e05dc2b6bcff01bbe3a4ab9230da242ddbcc6a2",
            ),
        )
        with self.assertRaises(ValueError):
            probe_project23.verify({"dispatches": dict(info, overrides=0)})

    def test_selector_evidence(self):
        from rtl import check_stop23

        data = read("results/commit23.json")
        vectors = data["vectors"]
        self.assertEqual(vectors["patterns"], 4 * 15 * 128 * 19)
        self.assertEqual(vectors["invalid"], 196)
        self.assertEqual(
            vectors["total"],
            vectors["patterns"] + vectors["invalid"] + sum(vectors["replayed"].values()),
        )
        self.assertEqual(set(vectors["replayed"]), set(cache23.MODELS))
        self.assertEqual(data["property"], "all binary inputs, ok == 1")
        with patch.object(check_stop23, "vectors", return_value=vectors):
            self.assertEqual(check_stop23.verify(data), vectors["total"])
            for key, invalid in (("passed", 0), ("property", "unknown"), ("vectors", {})):
                with self.assertRaises(ValueError):
                    check_stop23.verify(dict(data, **{key: invalid}))
            altered = deepcopy(data)
            altered["synthesis"]["generic_cells"] += 1
            with self.assertRaises(ValueError):
                check_stop23.verify(altered)

    def test_schedule(self):
        for size, n, arms in (("0.6B", 128, 4), ("1.7B", 32, 2), ("4B", 32, 2), ("8B", 64, 3)):
            questions, methods = campaign23.study(size)
            self.assertEqual(
                Counter(q["category"] for q in questions),
                {"Math": n // 2, "Conversation": n // 4, "Coding": n // 4},
            )
            self.assertEqual(len(methods), arms)
            rotations = list(campaign23.schedule(size))
            self.assertEqual(len(rotations), arms**2)
            for i in range(arms):
                block = rotations[i * arms : (i + 1) * arms]
                self.assertEqual(len({tuple(w[2]) for w in block}), 1)
                self.assertEqual(set(block[0][2]), {q["id"] for q in questions})
                self.assertEqual({w[1] for w in rotations[i::arms]}, set(methods))
        with self.assertRaises((ValueError, KeyError)):
            campaign23.study("unknown")

    def test_profiles(self):
        from dataclasses import make_dataclass

        TestRoute = make_dataclass("TestRoute", ["packed", "name", "kv", "splits", "cached"])
        for size in cache23.MODELS:
            for n in (16, 32, 256, 768, 2048):
                for method in ("scalar", "vector", "draft", "nova"):
                    r = TestRoute(4 if size == "8B" else 12, "p", "k8v6", 32, False)
                    with patch("study.make_route", return_value=r) as build:
                        actual = cache23.serving_route(size, n, method)
                    build.assert_called_once_with("w4kv6" if size == "8B" else "w12kv8", n)
                    self.assertEqual(actual.name, "w4kv8" if size == "8B" else "p")
                    self.assertEqual(actual.kv, "k16v8")
                    self.assertEqual(actual.cached, method == "nova")
                    self.assertLessEqual(actual.splits, n)
        with self.assertRaises(ValueError):
            cache23.profile("80B")

    def test_cache_whole_matrices(self):
        layers = [
            {
                name: SimpleNamespace(rows=n, cols=128)
                for n, name in enumerate(("qkv", "attn", "pair", "down"), 1)
            }
        ] * 2
        reserve = cache23.RESERVE
        self.assertEqual(list(cache23.plan(layers, reserve)), [])
        self.assertEqual(list(cache23.plan(layers, reserve + 255)), [])
        for free in (reserve + 256, reserve + 593, reserve + 8192):
            for budget in (0, 255, 262, 1024, 1111, 8192):
                result = list(cache23.plan(layers, free, budget))
                self.assertLessEqual(sum(n for _, n in result), min(budget, free - reserve))
                for w, n in result:
                    self.assertEqual(n, 2 * w.cols * w.rows)
        with self.assertRaises(ValueError):
            list(cache23.plan(layers, reserve, -1))
        with self.assertRaises(ValueError):
            list(cache23.plan(layers, reserve, cache23.BUDGET + 1))

    def test_w4_chat_bank(self):
        class Small(Route):
            packed = 4

        e = Engine()
        e.ngrams = object()
        with wide.DecodeBank(e, variant="nova") as bank:
            with wide.Program(e, Small(1), 16, bank=bank) as graph:
                graph.finish = lambda count: [[42, 151645][:count]]
                self.assertEqual(live.complete(graph, [42] * 16, 2, "nova")["trace"], [[1, 1, 0]])
                with self.assertRaises(ValueError):
                    live.complete(graph, [42] * 16, 2, "vector")

            class Legacy(Small):
                kv = "k8v6"

            with self.assertRaises(ValueError):
                wide.Program(e, Legacy(1), 16, bank=bank)

    def test_counter_and_projection_changes(self):
        raw = read("results/traffic23-8B.json")
        for mutation in (
            lambda r: r.update(bits=12),
            lambda r: r.update(table_sha256=""),
            lambda r: r.update(cache_bytes=cache23.BUDGET + 1),
            lambda r: r["logits"][1].update(nova="a" * 64),
            lambda r: r["windows"][0].update(end_mj=0),
            lambda r: r["windows"][0]["responses"][0].update(ids=[0]),
            lambda r: r["windows"][0]["order"].reverse(),
        ):
            trial = deepcopy(raw)
            mutation(trial)
            with self.assertRaises(ValueError):
                audit23.validate(trial, "8B")
        first = next(iter(raw["math"].values()))
        first["assisted"]["ids"][0] = -1
        with self.assertRaises(ValueError):
            audit23.arithmetic(raw, campaign23.study("8B")[0])


if __name__ == "__main__":
    unittest.main()
