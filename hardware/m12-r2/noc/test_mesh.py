import unittest
from collections import Counter
from unittest.mock import patch

import mesh


class MeshTests(unittest.TestCase):
    def test_sites_and_fair_resources(self):
        for mode, count in zip(mesh.MODES, (1, 4)):
            loc, edges, source, positions, _ = mesh.topology(mode)
            self.assertEqual(len(loc), 163)
            self.assertEqual(len(source), 163)
            self.assertEqual(len(positions), 387)
            self.assertEqual(len(edges), 224)
            self.assertEqual(len({loc[c] for c in mesh.CORES}), 64)
            self.assertEqual(loc["C00"], (0, 7))
            self.assertEqual(loc["C63"], (7, 0))
            self.assertEqual(loc["HOST"], (0, 1))
            self.assertEqual(loc["DX"], (7, 3))
            self.assertEqual(loc["DY"], (3, 7))
            for h in range(3):
                ports = Counter(loc[p] for p in mesh.HBM if p.startswith(f"H{h}."))
                self.assertEqual(len(ports), count)
                self.assertEqual(set(ports.values()), {32//count})

    def test_route_and_single_packet_latency(self):
        # C00 (0,7) to C63 (7,0), first X then Y. Injection and delivery each take a tick.
        path = list(mesh.route((0, 7), (7, 0)))
        self.assertEqual([edge[1] for edge in path],
                         [(x, 7) for x in range(1, 8)] + [(7, y) for y in range(6, -1, -1)])
        case = mesh.simulate([(5, "C00", "C63")], "striped")
        self.assertEqual((case["cycles"], case["hops"], case["max_ticks"]), (21, 14, 16))
        local = mesh.simulate([(0, "C08", "H2.31")], "concentrated")
        self.assertEqual(local["hops"], 1)

    def test_half_duplex_arbitration(self):
        # C16 and H2.00 share a router on the concentrated map.
        seq = [(0, "C16", "H2.00"), (1, "H2.00", "C16"), (2, "C16", "H2.00"),
               (3, "H2.00", "C16")]
        result = mesh.simulate(seq, "concentrated")
        self.assertEqual(result["half_duplex_contentions"], 2)
        self.assertEqual(result["cycles"], 6)
        self.assertEqual(result["endpoint_egress"]["C16"], 128)
        self.assertEqual(result["endpoint_ingress"]["C16"], 128)

    def test_backpressure_and_round_robin_drain(self):
        packets = [(t, c, "DY") for t in range(6) for c in mesh.CORES]
        result = mesh.simulate(packets, "striped", depth=1)
        self.assertEqual(result["fifo_peak"], 1)
        self.assertEqual(result["fifo_end_packets"], 0)
        self.assertLessEqual(result["peak_resident_packets"], 387)
        self.assertGreater(result["downstream_full_ticks"], 0)
        self.assertGreater(result["source_full_ticks"], 0)
        self.assertGreater(result["arbitration_losses"], 0)
        self.assertEqual(result["endpoint_egress"]["DY"], 384*64)
        self.assertGreaterEqual(result["cycles"], 384)
        self.assertTrue(all(result["endpoint_ingress"][c] == 6*64 for c in mesh.CORES))

    def test_wrong_delivery_is_rejected(self):
        topo = mesh.topology("concentrated")
        topo[-1][(0, 7), "C63"] = -1
        with patch.object(mesh, "topology", return_value=topo):
            with self.assertRaisesRegex(ValueError, "Misdirected"):
                mesh.simulate([(0, "C00", "C63")], "concentrated")

    def test_blocked_cycle_and_deadline(self):
        # Introduce a non-XY loop into a single input, with no free credit.
        topo = mesh.topology("striped")
        topo[-1][(0, 7), "C63"] = topo[2]["C00"]
        with patch.object(mesh, "topology", return_value=topo):
            with self.assertRaisesRegex(ValueError, "No forward progress"):
                mesh.simulate([(0, "C00", "C63")], "striped", depth=1)
        with self.assertRaisesRegex(ValueError, "Drain deadline"):
            mesh.simulate([(0, "C00", "C63")], "striped", max_cycles=3)

    def test_invalid_inputs(self):
        for packets in ([], [(-1, "C00", "C01")], [(0, "H3.00", "C01")],
                        [(0, "HOST", "HOST")], [(1, "C00", "DY"), (0, "C00", "DX")]):
            with self.assertRaises(ValueError):
                mesh.simulate(packets, "striped")
        with self.assertRaises(ValueError):
            mesh.simulate([(0, "C00", "DY")], "striped", depth=0)
        with self.assertRaises(ValueError):
            mesh.placement("missing")

    def test_balanced_read_matrix_and_independent_cut(self):
        seq = mesh.trace(("all_to_all", 64, 1, 0, 0))
        self.assertEqual(Counter((s, d) for _, s, d in seq),
                         Counter((s, d) for s in mesh.HBM for d in mesh.CORES))
        trial = mesh.simulate(seq, "concentrated")
        self.assertEqual(trial["busiest_edge"], ((0, 5), (1, 5)))
        self.assertEqual(trial["busiest_edge_flits"], 32*7*8)
        self.assertGreaterEqual(trial["cycles"], 32*7*8)
        self.assertEqual(trial["hops"], sum(abs(x-xx)+abs(y-yy) for x, y in ((6, 0), (1, 0), (0, 5))
                                            for xx in range(8) for yy in range(8))*32)

    def test_paired_runs_and_trace_accounting(self):
        report = mesh.evaluate()
        for workload, total in (("read_calibration", 6144), ("inference", 3084), ("full_training", 6342)):
            runs = report["workloads"][workload]
            for mode in mesh.MODES:
                trial = runs[mode]
                self.assertEqual(trial["ingress_bytes"], total*64)
                self.assertEqual(trial["egress_bytes"], total*64)
                self.assertEqual(trial["cycles"], sum(s["cycles"] for s in trial["stages"].values()))
                if workload != "read_calibration":
                    for port in ("HOST", "DX", "DY"):
                        self.assertGreater(trial["ingress_by_group"][port], 0)
                        self.assertGreater(trial["egress_by_group"][port], 0)
            for phase, base in runs["concentrated"]["stages"].items():
                candidate = runs["striped"]["stages"][phase]
                for key in ("trace_sha256", "endpoint_ingress", "endpoint_egress"):
                    self.assertEqual(base[key], candidate[key])
            self.assertLess(runs["striped"]["cycles"], runs["concentrated"]["cycles"])
        exchange = report["workloads"]["full_training"]
        self.assertGreater(exchange["striped"]["stages"]["gradient_exchange"]["cycles"],
                           exchange["concentrated"]["stages"]["gradient_exchange"]["cycles"])


if __name__ == "__main__":
    unittest.main()
