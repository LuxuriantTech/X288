"""Cross-check the published v2.1 traces and reject inconsistent evidence."""

import unittest
from copy import deepcopy

from audit import read
from audit21 import SPEED, validate_speed, replay, compare
from service_audit import audit_service
import probe21


class ReleaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = read(SPEED)
        cls.plain = read("results/math-0.6B.json")["rows"]

    def reject(self, edit):
        data = deepcopy(self.raw)
        edit(data)
        with self.assertRaises(ValueError):
            validate_speed(data, self.plain)

    def test_orders_and_ids(self):
        def first(data):
            return next(iter(data["rows"].values()))["passes"][0]

        self.reject(lambda data: first(data)["order"].reverse())
        self.reject(lambda data: first(data)["bank"]["ids"].__setitem__(0, -1))
        self.reject(lambda data: first(data)["adaptive"]["trace"][0].__setitem__(2, 25))
        self.reject(lambda data: data["rows"].pop("M-12"))

    def test_setup_and_energy(self):
        self.reject(lambda data: data["setup"][0]["bank"].update(setup_us=0))
        self.reject(lambda data: data["setup"][0]["order"].reverse())
        self.reject(lambda data: data["energy"].pop())
        self.reject(lambda data: data["energy"][0].update(end_mj=0))

    def test_nearest_tie_and_mismatch(self):
        # The second 8 has a different successor. The last 8 must use the nearer match.
        prefix = [8, 3, 8, 2]
        replay(prefix, [8, 2, 7], [[4, 2, 1]])
        with self.assertRaises(ValueError):
            replay(prefix, [8, 3, 7], [[4, 2, 1]])
        with self.assertRaises(ValueError):
            replay(prefix, [8, 2, 7], [[4, 2, 2]])

    def test_bootstrap_paired_unit(self):
        result = compare([2, 4, 8], [1, 2, 4])
        self.assertEqual(result["ci95"], [100, 100])
        self.assertEqual(result["faster"], 3)

    def test_serving_boundaries(self):
        record = read("results/serving-2.1.json")
        row = record["streams"][0]["requests"][0]
        row["hit"] = True
        with self.assertRaises(ValueError):
            audit_service(record, self.raw)
        row["hit"] = False
        record["energy"][-1]["ids"][0][0] = -1
        with self.assertRaises(ValueError):
            audit_service(record, self.raw)

    def test_math_http_boundary(self):
        record = read("results/api-2.1.json")
        self.assertEqual(probe21.check(record), 6)
        record["calls"][3]["status"] = 200
        with self.assertRaises(ValueError):
            probe21.check(record)


if __name__ == "__main__":
    unittest.main()
