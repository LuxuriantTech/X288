"""Offline regression and evidence-corruption tests. No driver, model or third-party modules."""

import itertools
from unittest import TestCase, main
from audit import case, check_time, load, summary, METHODS, fidelity
from replay import lookup, trials, ids_ok


class Protocol(TestCase):
    def test_overlap(self):
        self.assertEqual(lookup([1, 2, 1, 2], 8), (2, [1, 2, 1, 2, 1, 2, 1]))

    def test_recency(self):
        self.assertEqual(lookup([1, 2, 3, 1, 2, 4, 1, 2], 4), (2, [4, 1, 2]))

    def test_empty_match(self):
        self.assertEqual(lookup([1, 2, 3, 4], 2), (0, [4]))

    def test_suffix_limit(self):
        self.assertEqual(lookup([4] * 90, 4), (24, [4, 4, 4]))

    def test_independent_suffix(self):
        for n in range(1, 9):
            for word in itertools.product((0, 1), repeat=n):
                xs = list(word)
                best = max(
                    ((k, j) for k in range(1, n) for j in range(k, n) if xs[j - k : j] == xs[-k:]),
                    default=(0, n - 1),
                )
                pattern = xs[best[1] :]
                self.assertEqual(lookup(xs, 8), (best[0], (pattern * 7)[:7]))

    def test_partial(self):
        self.assertEqual(len(list(trials([1, 2, 1], [2, 1, 99], [[4, 2, 2]], 4))), 1)

    def test_reject_stale(self):
        with self.assertRaises(ValueError):
            list(trials([1, 2, 1], [2, 1, 99, 3], [[4, 3, 2]], 4))

    def test_reject_wrong_suffix(self):
        with self.assertRaises(ValueError):
            list(trials([1, 2, 1], [2, 1], [[2, 1, 1]], 2))

    def test_reject_truncated(self):
        with self.assertRaises(ValueError):
            list(trials([7], [1, 2], []))

    def test_no_trailing_calls(self):
        with self.assertRaises(ValueError):
            list(trials([7], [1], [[2, 1, 0]]))

    def test_tokens(self):
        self.assertTrue(ids_ok([0, 151935], 2))
        for bad in ([True], [151936], [-1], [1.0], []):
            self.assertFalse(ids_ok(bad, 1))


class Evidence(TestCase):
    def fixture(self):
        return load("results/run-10101.json")["cases"]["station_1024"]

    def reject(self, r):
        with self.assertRaises(ValueError):
            case(r, 1024, 65, 5, METHODS)

    def test_logit(self):
        z = load("results/fidelity.json")
        z["cases"]["seat_map"]["w12kv8"]["trials"]["4"]["different_bits"] = 1
        with self.assertRaises(ValueError):
            fidelity(z, z["device"])

    def test_edited_id(self):
        r = self.fixture()
        r["paths"]["v1"]["ids"][11] += 1
        self.reject(r)

    def test_timing(self):
        for t in (0, -1, float("nan"), float("inf"), True, 0.5):
            with self.assertRaises(ValueError):
                check_time(dict(wall_us=t, prefill_us=2, decode_us=2))

    def test_energy(self):
        r = self.fixture()
        r["paths"]["w12"]["energy"]["stop_mj"] = 1
        self.reject(r)

    def test_order(self):
        r = self.fixture()
        r["order"][0][0] = r["order"][0][1]
        self.reject(r)

    def test_bad_trace(self):
        r = self.fixture()
        r["paths"]["v1"]["trace"][2][1] = 8
        self.reject(r)

    def test_short_trial(self):
        r = self.fixture()
        r["paths"]["w4"]["samples"].pop()
        self.reject(r)

    def test_frozen_release(self):
        self.assertEqual(summary(), load("results/summary.json"))


if __name__ == "__main__":
    main()
