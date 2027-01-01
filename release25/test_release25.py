"""Exercise the actual HTTP handler with a CPU fixture, and replay the release files."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import audit250
import replay25
import serve25
import serve


class LocalProtocol(unittest.TestCase):
    def test_handler_and_format_boundary(self):
        # The handler, HTTP client, request text and trace IDs are real.
        # Only the model and detokenization are stand-ins in this host test.
        fixtures = {prompt: key for key, prompt in serve25.fixtures()}
        self.assertEqual(len(fixtures), 4)
        raw = dict(scalar={})
        for group in ("structured", "long"):
            raw["scalar"].update(replay25.historical(group)["scalar"])

        def clipped(ids):
            return ids[:-1] if ids[-1] in (151643, 151645) else ids

        def decode(ids, skip_special_tokens=True):
            return " ".join(map(str, ids))

        class Fixture:
            tokenizer = SimpleNamespace(decode=decode)

            def complete(self, messages, limit, *, math=False):
                prompt = messages[0]["content"]
                if prompt in fixtures:
                    key = fixtures[prompt]
                    ids = raw["scalar"][key]["ids"]
                    end = "length" if len(clipped(ids)) == limit else "stop"
                    return dict(
                        text=decode(clipped(ids)),
                        prompt_tokens=int(key.split("-")[-1]),
                        completion_tokens=len(ids),
                        finish_reason=end,
                    )
                if prompt.endswith(" extra input") or (math and limit < 48):
                    raise ValueError("outside the test protocol")
                return dict(
                    text="48" if math else "Brussels",
                    prompt_tokens=22,
                    completion_tokens=1,
                    finish_reason="length" if limit == 1 else "stop",
                )

        with (
            patch.object(serve, "MODEL", "x288-qwen3-8b"),
            patch.dict(sys.modules, {"generate": SimpleNamespace(clipped=clipped)}),
        ):
            api = serve25.smoke(Fixture(), raw)
        self.assertEqual(serve25.verify(api, raw), 11)
        for key in ("finish", "text", "usage", "scalar_sha256"):
            broken = deepcopy(api)
            broken["replies"][-1][key] = "incorrect"
            with self.assertRaises(ValueError):
                serve25.verify(broken, raw)
        api["oversize_status"] = 200
        with self.assertRaises(ValueError):
            serve25.verify(api, raw)


class PublishedEvidence(unittest.TestCase):
    def test_admission_timing(self):
        records = replay25.read(audit250.RESULTS / "idle.json")
        actual = audit250.admission(records)
        self.assertEqual(set(actual), set(audit250.PHASES))
        records["inference"]["preflight"][-1]["busy_pct"] = 13
        with self.assertRaises(ValueError):
            audit250.admission(records)

    def test_training_duration(self):
        training = replay25.read(audit250.RESULTS / "training.json")
        with self.assertRaisesRegex(ValueError, "exceeds admission"):
            audit250.training(training, 640, dict(duration=0))

    def test_agreement_of_displays(self):
        expected = replay25.read(audit250.RESULTS / "summary.json")
        audit250.presentation(expected, False)
        expected["http_checks"] -= 1
        with self.assertRaisesRegex(ValueError, "Summary drift"):
            audit250.presentation(expected, False)


if __name__ == "__main__":
    unittest.main()
