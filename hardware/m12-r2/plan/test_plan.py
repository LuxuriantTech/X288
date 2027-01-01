import unittest
from unittest.mock import patch
import plan


class TestCoverage(unittest.TestCase):
    def test_graph(self):
        shapes, wires, _, lengths = plan.design()
        self.assertEqual(len(shapes[150]), 64*190)
        self.assertEqual(len(lengths),64)
        self.assertEqual(set(lengths),{13695000})
        nodes={"C00"}
        # Every site and every external endpoint must be reachable.
        for _ in range(18):
            for a,b,*_ in wires:
                if a in nodes or b in nodes:
                    nodes.update((a,b))
        self.assertEqual(nodes,{"C%02d"%i for i in range(64)}|{"H0","H1","H2","DX","DY","HOST"})
        self.assertEqual(len({(a,b) for a,b,*_ in wires}),127)
        for k in nodes:
            if k.startswith("H") and k!="HOST":
                self.assertEqual(sum(a==k for a,*_ in wires),4)

    def test_lane_arrays(self):
        shapes=plan.design()[0]
        self.assertEqual(len(shapes[152]),64*2*1024)
        self.assertEqual(plan.lane_extent(),(18858,18864))
        pipes=[plan.rect(a) for a in plan.rows("floorplan")
               if a["die"]=="Q2" and a["kind"]=="tensor"]
        for i,b in enumerate(pipes):
            group=shapes[152][i*1024:i*1024+1024]
            self.assertTrue(all(plan.inside(x,b,-936) for x in group))
            self.assertEqual(len({t[0] for t in group}),64)
            self.assertEqual(len({t[1] for t in group}),16)
            self.assertEqual(len(set(group)),1024)

    def test_feedback_alternative(self):
        shapes=plan.design()[0]
        self.assertEqual(len(shapes[153]),131072)
        self.assertEqual(plan.lane_extent("feedback"),(18942,18864))
        pipes=[plan.rect(a) for a in plan.rows("floorplan")
               if a["die"]=="Q2" and a["kind"]=="tensor"]
        for i,b in enumerate(pipes):
            group=shapes[153][i*1024:i*1024+1024]
            self.assertTrue(all(plan.inside(x,b,-936) for x in group))
            self.assertEqual(len(set(group)),1024)
        with self.assertRaisesRegex(ValueError,"lane clearance"):
            plan.slots(pipes[0],(22218,22176))

    def test_wider_halo(self):
        with patch.object(plan,"HALO",1000), self.assertRaisesRegex(ValueError,"lane clearance"):
            plan.slots((0,0,1416194,333722),plan.lane_extent())

    def test_smaller_pipe(self):
        with self.assertRaisesRegex(ValueError,"array outside"):
            plan.slots((0,0,1416194,330000),plan.lane_extent())

    def test_aperture_violation(self):
        with patch.object(plan,"PITCH",336), self.assertRaisesRegex(ValueError,"overflow"):
            plan.design()

    def test_wrong_die_orientation(self):
        old=plan.rows
        def mutated(name):
            r=old(name)
            if name=="tiles":
                next(a for a in r if a["die"]=="Q2")["y_mm"]="4"
            return r
        with patch.object(plan,"rows",mutated),self.assertRaisesRegex(ValueError,"orientation"):
            plan.design()

