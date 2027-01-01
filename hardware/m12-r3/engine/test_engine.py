"""Regression tests for the evidence checker. No HDL tools or network access."""
import json
from pathlib import Path
import unittest

import audit
import oracle


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(Path(__file__).with_name("results.json").read_text(encoding="ascii"))

    def test_archive(self):
        audit.check(self.report)

    def test_drop_control(self):
        del self.report["mutations_rejected"]["wrong_owner"]
        with self.assertRaisesRegex(ValueError, "negative controls"):
            audit.check(self.report)

    def test_counter_and_log_changed_together(self):
        row = self.report["simulation"]["faults"]
        row["reads"] += 1
        self.report["pass_log"][6] = self.report["pass_log"][6].replace("reads=437", "reads=438")
        with self.assertRaisesRegex(ValueError, "transfer count"):
            audit.check(self.report)

    def test_duplicate_field(self):
        log = self.report["pass_log"][1].replace("cycles=", "reads=")
        with self.assertRaises(ValueError):
            audit.parse_pass(log)

    def test_bad_signed_operand(self):
        vectors, cpu = oracle.generate()
        blocks = audit.split_cases(vectors)
        lines = blocks[16].splitlines(keepends=True)
        self.assertEqual(lines[2], b"8080808080808080\n")
        lines[2] = b"808080808080807f\n"
        blocks[16] = b"".join(lines)
        with self.assertRaisesRegex(ValueError, "ack_corruption core 0 oracle"):
            audit.validate_vectors(b"".join(blocks), cpu)

    def test_missing_case(self):
        self.report["pass_log"].pop()
        with self.assertRaisesRegex(ValueError, "simulation coverage"):
            audit.check(self.report)


if __name__ == "__main__":
    unittest.main()
