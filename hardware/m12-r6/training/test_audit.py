# SPDX-License-Identifier: Apache-2.0
"""Regression tests for the offline audit. Run from the release root."""
import copy
import unittest

from audit import HERE, read, validate
from run import load


class AuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = read(HERE / "results.json")

    def test_record(self):
        validate(self.record)

    def test_mutations(self):
        for path, replacement in [
            (("sha256", "optdigits.tra"), "0" * 64),
            (("test_n",), 3823),
            (("runs", 0, "parameters"), 26123),
            (("runs", 0, "seed"), 1206),
            (("runs", 1, "precision"), "fp32"),
            (("runs", 2, "steps"), 280),
            (("runs", 3, "test", "correct"), 1798),
            (("runs", 4, "test", "accuracy"), -1),
            (("runs", 5, "train", "loss"), float("nan")),
            (("runs", 6, "max_abs_updates", 1), 0),
            (("runs", 7, "cuda_ms"), -1),
            (("runs", 7, "peak_allocated_bytes"), 4096),
            (("runs", 1, "before", "loss"), 101.0),
        ]:
            with self.subTest(path=path):
                node = record = copy.deepcopy(self.record)
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = replacement
                with self.assertRaises(ValueError):
                    validate(record)

    def test_invalid_data(self):
        from unittest.mock import Mock
        directory = Mock()
        directory.__truediv__ = Mock(return_value=Mock(read_bytes=lambda: b"0,1\n"))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            load("optdigits.tra", directory)


if __name__ == "__main__":
    unittest.main()
