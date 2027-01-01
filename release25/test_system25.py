"""Host-only checks of admission, length handling and numerical launch plans."""

from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import json
import os
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import protocol25
import idle25
import decode25
import serve25
import audit250
import test_replay25


class AdmissionTests(unittest.TestCase):
    def test_application_check_precedes_cuda(self):
        with (
            patch.object(idle25, "occupied", return_value=True),
            patch.object(idle25.base, "read") as read,
        ):
            with self.assertRaises(idle25.base.Busy):
                with idle25.Guard("Editor.exe", False, ["Example.exe"]):
                    self.fail("A busy host was admitted")
            read.assert_not_called()

    def test_monitor_failure_is_fatal(self):
        guard = idle25.Guard("Example.exe", False, ["Viewer.exe"])
        with patch.object(idle25, "occupied", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                guard.sample()
        with self.assertRaises(idle25.base.Busy):
            guard.poll()

    def test_recognize_secondary_application(self):
        watched = idle25.names("Other.exe", ["Graphics.exe"])
        for task in ("graphics.exe", "GAME-Win64-Shipping.exe", "OTHER.EXE"):
            with (
                patch.object(idle25, "os", SimpleNamespace(name="nt")),
                patch.object(
                    idle25.base, "command", return_value=f'"{task}","456","Console","2","20,000 K"'
                ),
            ):
                self.assertTrue(idle25.occupied(watched))

    def test_filenames_only(self):
        for name in ("*.exe", "folder/app.exe", "program", ""):
            with self.assertRaises(ValueError):
                idle25.names(name, [])

    def test_admission_rejects_overlap(self):
        example = json.loads((HERE.parent / "release24/results/idle.json").read_bytes())[
            "inference"
        ]
        records = {
            k: dict(example, phase=k, watch_count=2, shipping_check=True) for k in audit250.PHASES
        }
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            audit250.admission(records)


class PlanTests(unittest.TestCase):
    def test_grid_size(self):
        class Fake:
            def launch(self, name, b, t, *args, rows):
                return b * t * rows // 32

        for n, s in decode25.GEOMETRIES:
            for b in decode25.WIDTHS:
                args = (None,) * 6 + (s, None)
                for name in decode25.PLANS:
                    expected = 32 * b * s // (4 if name == "group4" else 2)
                    self.assertEqual(decode25.attention(Fake(), name, b, args), expected)

    def test_minimum_speed_gate(self):
        for score, label in ((100, "original"), (98, "original"), (97.9, "group4")):
            scores = {"original": [100] * 6, "group2": [104] * 6, "group4": [score] * 6}
            self.assertEqual(decode25.select(scores), label)

    def test_digest_and_schedule(self):
        raw = test_replay25.calibration("local")
        self.assertEqual(len(decode25.verify(raw)), 12)
        raw["cases"][0]["direct_cache"] = "0" * 64
        with self.assertRaises(ValueError):
            decode25.verify(raw)

    def test_length_boundary(self):
        class Stub:
            pass

        api = serve25.Session(None, None, None, {}, None, 2)
        events = []

        class Resource:
            def close(self):
                events.append("closed")

        api.engine = Stub()
        api.engine.prefills = {1024: "first", 8192: "last"}
        for n in api.engine.prefills:
            api.programs[n] = (Resource(), None)
        api.evict()
        self.assertEqual(list(api.engine.prefills), [8192])
        self.assertEqual(events, ["closed"])
        api.close()
        self.assertFalse(api.programs)
        self.assertGreaterEqual(protocol25.CAPACITY, serve25.MAX_INPUT + serve25.MAX_OUTPUT + 8)

    @unittest.skipUnless(os.environ.get("X288_TOKENIZER_JSON"), "Optional production tokenizer")
    def test_reconstruct_api(self):
        from tokenizers import Tokenizer
        from backend import encode_chat

        tok = Tokenizer.from_file(os.environ["X288_TOKENIZER_JSON"])
        ids = {k: v for group in protocol25.inputs().values() for k, v in group.items()}
        for key, text in serve25.fixtures():
            self.assertEqual(encode_chat(tok, [dict(role="user", content=text)]), ids[key])
        self.assertGreater(
            len(encode_chat(tok, [dict(role="user", content=text + " extra input")])), 8192
        )

    @unittest.skipUnless(os.environ.get("X288_TEST_NVRTC"), "Optional NVRTC")
    def test_compile(self):
        from device import compile_cuda

        ptx, _ = compile_cuda(decode25.source(), 89)
        for symbol in ("append25", "group25_2", "group25_4"):
            self.assertIn(symbol.encode(), ptx.value)


if __name__ == "__main__":
    unittest.main()
