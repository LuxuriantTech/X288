"""Standard-library tests. All records here are synthetic and kept in memory."""
import hashlib
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __package__:
    from . import audit, run
else:
    import audit
    import run


def fixture(size):
    rev, count, _, digest = run.MODELS[size]
    rows = [dict(case=k, expected=e, input_tokens=2050 if k == "retrieval" else 60,
                 output=e, tokens=[15, 16, 151645], exact=True,
                 ns=[[1000000, 4000000], [2000000, 4000000], [3000000, 4000000]],
                 peak_bytes=2 * count + 4096) for k, _, e in run.cases()]
    return dict(schema="qwen3-cuda-v1", model="Qwen/Qwen3-" + size, revision=rev,
                manifest=digest, parameters=count, batch=1, repeats=3, limit=40, rows=rows,
                gpu="TEST ONLY", gpu_bytes=96 << 30, dtype="bf16", attention="sdpa",
                python="test", torch="test", cuda="test", transformers="test", safetensors="test",
                summary=dict(correct=4, cases=4, median_ttft_ms=2.0, decode_tokens_per_s=500.0,
                             peak_bytes=2 * count + 4096))


class Tests(unittest.TestCase):
    def test_sizes_and_metrics(self):
        for size, (_, _, n, _) in run.MODELS.items():
            doc = fixture(size)
            self.assertEqual(audit.verify(doc, size), doc["summary"])
            self.assertEqual(n, len([s for s in run.files(n) if s.endswith(".safetensors")]))

    def test_evidence_rejection(self):
        wrong = [
            ("revision", "main"), ("manifest", ""), ("parameters", 0), ("gpu_bytes", 1),
            ("batch", True), ("rows", []), ("summary", {}), ("cuda", ""),
        ]
        for k, v in wrong:
            doc = fixture("4B")
            doc[k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                audit.verify(doc, "4B")
        for k, v in [("tokens", [3]), ("tokens", [151645, 4, 151645]), ("input_tokens", 0),
                     ("tokens", [-1, 2, 151645]), ("ns", [[0, 4000000]] * 3),
                     ("ns", [[123, 123]]), ("peak_bytes", 3), ("exact", 1), ("output", "95."),
                     ("expected", "94"), ("case", "other")]:
            doc = fixture("0.6B")
            doc["rows"][0][k] = v
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                audit.verify(doc, "0.6B")

    def test_empty_and_duplicate_json(self):
        root = Mock()
        root.glob.return_value = []
        with self.assertRaisesRegex(ValueError, "No recorded"):
            audit.audit(root)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            json.loads('{"batch":1,"batch":2}', object_pairs_hook=audit.unique)

    def test_prompt_answers(self):
        cases = run.cases()
        self.assertEqual([c[2] for c in cases], ["95", "12,13,25,36,48,59,67,72,84,91", "yes", "3528"])
        self.assertEqual(cases[-1][1].count("Bin 073 holds batch 3528."), 1)

    def test_hash_kinds(self):
        from io import BytesIO
        for name in ("config.json", "model.safetensors", "tokenizer.json"):
            path = Mock()
            path.name = name
            path.suffix = "." + name.split(".")[-1]
            path.stat.return_value.st_size = 3
            path.open.return_value = BytesIO(b"abc")
            expected = (hashlib.sha1(b"blob 3\0abc") if name == "config.json"
                        else hashlib.sha256(b"abc"))
            self.assertEqual(run.fingerprint(path), name + " " + expected.hexdigest())

    def test_cache_stop_and_timing(self):
        class Logits:
            def __init__(self, value):
                self.value = value

            def __getitem__(self, index):
                return self

            def argmax(self, dim, keepdim):
                return self

            def item(self):
                return self.value

        model = Mock(side_effect=[SimpleNamespace(logits=Logits(i), past_key_values=f"cache{i}")
                                  for i in [24, 20, 151645]])
        with patch.object(run.time, "perf_counter_ns", side_effect=[100, 160, 180, 193]):
            self.assertEqual(run.generate(Mock(), model, "prompt", 4), ([24, 20, 151645], [60, 33]))
        self.assertEqual([c.kwargs["past_key_values"] for c in model.call_args_list],
                         [None, "cache24", "cache20"])

    def test_output_rules(self):
        for ids, answer, expected in [([24, 20, 151645], " 95\n", True), ([24, 20, 151643], "95.", False),
                                      ([14] * 40, "95", False), ([151645], "", False)]:
            tok = Mock()
            tok.decode.return_value = answer
            with patch.object(run, "encode", return_value=SimpleNamespace(shape=[1, 60])), \
                 patch.object(run, "generate", return_value=(ids, [1, 2])) as gen:
                row = run.measure(Mock(), tok, Mock(), run.cases()[0])
            self.assertIs(row["exact"], expected)
            self.assertEqual([c.args[-1] for c in gen.call_args_list], [4, 40, 40, 40])

    def test_all_empty_decodes(self):
        doc = fixture("1.7B")
        for row in doc["rows"]:
            row.update(output="", tokens=[151643], exact=False, ns=[[2000000, 0]] * 3)
        doc["summary"].update(correct=0, decode_tokens_per_s=None)
        self.assertEqual(audit.verify(doc, "1.7B"), doc["summary"])


if __name__ == "__main__":
    unittest.main()
