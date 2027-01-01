"""Independent boundary, distribution, capacity and traffic sanity checks."""

from fractions import Fraction
from pathlib import Path
import random
import sys
import unittest

if __package__:
    from . import memory as m
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import memory as m


class Addressing(unittest.TestCase):
    def test_all_geometries_both_directions(self):
        rng = random.Random(288)
        for s in (2, 3, 5):
            for c in (36, 48, 64):
                size = c << 30
                end = 4 * s * size
                self.assertLess(end, 1 << 41)
                self.assertEqual(m.map_address(end - 1, s, c), (4 * s - 1, size - 1))
                points = [0, end - 1]
                for bit in range(41):
                    points.extend(x for x in (2**bit - 1, 2**bit, 2**bit + 1) if x < end)
                points.extend(rng.randrange(end) for _ in range(4096))
                for addr in points:
                    stack, offset = m.map_address(addr, s, c)
                    self.assertLess(stack, 4 * s)
                    self.assertLess(offset, size)
                    self.assertEqual(m.inverse_address(stack, offset, s, c), addr)
                for stack in range(4 * s):
                    for offset in (0, 1, 255, 256, size - 1, rng.randrange(size)):
                        addr = m.inverse_address(stack, offset, s, c)
                        self.assertEqual(m.map_address(addr, s, c), (stack, offset))

    def test_reject_out_of_range(self):
        for v in m.VARIANTS:
            s, c = v.stacks // 4, v.capacity
            for addr in (-1, False, 256.0, 4 * s * c * m.GIB, 2**41 - 1, 2**41):
                with self.assertRaises(ValueError):
                    m.map_address(addr, s, c)
            for pair in ((-1, 0), (4 * s, 0), (0, -1), (0, c * m.GIB), (True, 1)):
                with self.assertRaises(ValueError):
                    m.inverse_address(*pair, s, c)
        for dimensions in ((0, 36), (4, 48), (5, 65), (3.0, 36)):
            with self.assertRaises(ValueError):
                m.map_address(0, *dimensions)

    def test_stripes_and_page_transition(self):
        # Independent arithmetic oracle using 2 MiB page numbers.
        for s in (2, 3, 5):
            for page in range(8 * s):
                for stripe in (0, 1, s - 1, s, 8190, 8191):
                    line = (page // 4) * 8192 + stripe
                    for byte in (0, 255):
                        addr = page * 2**21 + 256 * stripe + byte
                        self.assertEqual(m.map_address(addr, s, 36),
                                         ((page % 4) * s + line % s, (line // s) * 256 + byte))

    def test_local_and_global_distribution(self):
        for v in m.VARIANTS:
            s = v.stacks // 4
            rows = {r["pattern"]: r for r in m.mapping(v)}
            self.assertEqual(rows["balanced_stream"]["stack_hits"], [8192] * v.stacks)
            local = rows["one_2MiB_page"]["stack_hits"]
            self.assertEqual(sum(local[:s]), 8192)
            self.assertLessEqual(max(local[:s]) - min(local[:s]), 1)
            self.assertFalse(any(local[s:]))
            self.assertEqual(rows["slot_alias_in_page"]["active_stacks"], 1)
            self.assertEqual(rows["page_heads_2MiB"]["active_stacks"], 4 if s == 2 else 4 * s)
            self.assertEqual(rows["page_heads_8MiB"]["active_stacks"], 1 if s == 2 else s)


class Budget(unittest.TestCase):
    def test_capacity_units_and_bandwidth(self):
        rows = [m.variant(v) for v in m.VARIANTS]
        self.assertEqual([r["budget_GB"] for r in rows], [259.2, 388.8, 518.4, 864, 1152])
        self.assertEqual([r["peak_TBps"] for r in rows], [20.48, 30.72, 43.008, 71.68, 71.68])
        self.assertEqual([r["conditional_density"] for r in rows], [False] * 4 + [True])
        self.assertEqual(rows[0]["rtl_aperture_bytes"], 309237645312)
        self.assertEqual(rows[0]["nominal_GB"], 288)
        self.assertEqual(rows[0]["min_local_pct_at_75"], 21.875)
        self.assertAlmostEqual(rows[3]["min_local_pct_at_75"], 77.678571)

    def test_weights_kv_and_training(self):
        self.assertEqual(m.qwen(), ("Qwen3-8B", 8190735360, 36, 5172334592))
        rows = {(v.name, r["model"], r["mode"], r["context_tokens"]): r
                for v in m.VARIANTS for r in m.workloads(v)}
        self.assertEqual(len(rows), 70)
        for model, state, kv in (("Qwen3-8B", 131051765760, 147456),
                                 ("405B-like", 6480000000000, 516096)):
            for v in m.VARIANTS:
                t = rows[v.name, model, "training_states", 0]
                self.assertEqual(t["total_bytes"], state)
                self.assertEqual(t["within_budget"], model == "Qwen3-8B")
                self.assertIsNone(t["local_scan_floor_ms"])
                for n in m.CONTEXTS:
                    for mode in ("W4+metadata", "BF16"):
                        r = rows[v.name, model, mode, n]
                        self.assertEqual(r["kv_bytes"], kv * n)
                        self.assertEqual(r["kv_sequence_ceiling"] > 0, r["within_budget"])
                        self.assertEqual(r["uniform_scan_floor_ms"] is not None, r["within_budget"])
        self.assertEqual(rows["20x48", "405B-like", "BF16", 131072]["remaining_bytes"], -13645734912)
        self.assertTrue(rows["20x48", "405B-like", "BF16", 32768]["within_budget"])
        self.assertTrue(rows["20x64", "405B-like", "BF16", 131072]["within_budget"])
        self.assertFalse(rows["8x36", "405B-like", "W4+metadata", 131072]["within_budget"])
        self.assertTrue(rows["12x36", "405B-like", "W4+metadata", 131072]["within_budget"])


class Mesh(unittest.TestCase):
    def test_flow_conservation_and_routes(self):
        for p in m.TRAFFIC:
            for s in (2, 3, 5):
                loads, links, remote = m.traffic_shares(p, s)
                self.assertEqual(sum(loads), 1)
                self.assertEqual(len(links), 8)
                self.assertLessEqual(remote, sum(links.values()))
                self.assertLessEqual(sum(links.values()), 2 * remote)
                for q in range(4):
                    incoming = sum(value for (_, dst), value in links.items() if dst == q)
                    outgoing = sum(value for (src, _), value in links.items() if src == q)
                    self.assertEqual(sum(loads[q*s:(q+1)*s]) + incoming - outgoing, Fraction(1, 4))
        _, edges, _ = m.traffic_shares("uniform", 3)
        self.assertEqual(set(edges.values()), {Fraction(1, 8)})
        _, edges, _ = m.traffic_shares("home0", 3)
        self.assertEqual(edges[0, 1], Fraction(1, 2))
        self.assertEqual(edges[0, 2], Fraction(1, 4))
        self.assertEqual(edges[1, 3], Fraction(1, 4))

    def test_hotspots_and_mesh_limits(self):
        v = m.VARIANTS[3]
        expected = [53.76, 48, 16, 8, 4, 2.688, 10.752]
        self.assertEqual([m.rate(v, p)["payload_limit_TBps"] for p in m.TRAFFIC], expected)
        self.assertEqual(m.rate(v, "uniform")["required_edge_TBps_at_hbm_limit"], 6.72)
        for v in m.VARIANTS:
            for p in m.TRAFFIC:
                limits = [m.rate(v, p, e)["payload_limit_TBps"] for e in m.EFFICIENCIES]
                self.assertEqual(limits, sorted(limits))
                self.assertLessEqual(max(limits), float(v.peak))


if __name__ == "__main__":
    unittest.main()
