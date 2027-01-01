"""Regression and negative controls for the R2 geometric assignment."""
from dataclasses import replace
from itertools import combinations
import unittest
from xml.etree import ElementTree

import escape as e


class TestGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps=list(e.ports())
        cls.result=e.evaluate()

    def test_module(self):
        m=self.result["module"]
        self.assertEqual((m["nets"],m["planar_segments"],m["sites_both_ends"]),(30720,92160,192000))
        self.assertEqual((m["local_pairs_checked"],m["inter_corridor_checks"]),(46080,66))
        self.assertEqual(m["minimum_corridor_gap_um"],2000)
        self.assertEqual(m["planar_lengths_um"],{8089:15360,8283:15360})
        self.assertEqual(m["one_end_site_classes"]["DQ"],24576)
        self.assertEqual(m["one_end_site_classes"]["AUX"],6144)

    def test_site_bijection(self):
        for p in (self.ps[0],self.ps[1],self.ps[2]):
            one,a=e.site_count(p,0)
            two,b=e.site_count(p,1)
            self.assertEqual(one,two)
            self.assertEqual(a,b)
            self.assertEqual(one,dict(DQ=2048,AUX=512,RETURN=2000,POWER=2000,SPARE=640,EXCLUDED=800))
            for channel in range(32):
                self.assertEqual(sum(c==channel for c,k,i in a),80)
        self.assertEqual([e.paired_rank(e.paired_rank(j)) for j in range(16)],list(range(16)))

    def test_no_duplicate_sites_on_the_module(self):
        coords={p.site(s,c,r) for p in self.ps for s in (0,1) for c in range(200) for r in range(40)}
        self.assertEqual(len(coords),192000)
        self.assertTrue(all(abs(x)<37000 and abs(y)<35000 for x,y in coords))

    def test_route_lengths_and_assignment(self):
        for p in self.ps:
            for j in range(16):
                path=e.route(p,0,j)
                self.assertEqual(path.length,8283 if j%2 else 8089)
                self.assertEqual(path.layer,1+j//4)
                self.assertEqual(path.dest[0]-path.source[0],18 if p.index==1 else 0)

    def test_prior_and_revised(self):
        self.assertEqual(self.result["selected_H1_shift_columns"],18)
        previous=self.result["previous_H1"]["H1_stacks"]
        self.assertEqual([r["memory_rim_um"] for r in previous],[175]*4)
        rims=[r["memory_rim_um"] for r in self.result["per_stack"]]
        self.assertEqual(rims.count(310),4)
        self.assertEqual(rims.count(1500),8)
        self.assertEqual(self.ps[1].field(1),(-18310,28000))
        self.assertEqual(self.ps[10].field(1),(18310,-28000))

    def test_unshifted_outer_stack_fails(self):
        with self.assertRaisesRegex(ValueError,"outside memory"):
            e.audit_port(replace(self.ps[1],remap=0))

    def test_crossed_dogbone_detected(self):
        good=[e.route(self.ps[0],0,j) for j in range(4)]
        crossed=[e.route(self.ps[0],0,j,offsets=(19,12)) for j in range(4)]
        self.assertEqual(e.channel_clearance(good),7)
        self.assertEqual(e.channel_clearance(crossed),0)

    def test_adjacent_columns_exact_local_minimum(self):
        # Exhaustive two-column neighbourhood across both endpoints, all four layers.
        for layer in range(4):
            routes=[e.route(self.ps[1],col,j) for col in (0,1) for j in range(layer*4,layer*4+4)]
            self.assertEqual(e.channel_clearance(routes),7)
            # Directly enumerate every potential via site in these two columns.
            for path in routes:
                obstacles=[]
                for side in (0,1):
                    for c in (20,21):
                        for r in range(40):
                            site=self.ps[1].site(side,c+side*18,r)
                            if site not in (path.points[0],path.points[-1]):
                                obstacles.append(e.box(site,site))
                self.assertEqual(min(e.distance(seg,v) for seg in path.segments() for v in obstacles),
                                 12 if path.rank%2==0 else 19)

    def test_perturbed_stack_geometry_rejected(self):
        altered=list(self.ps)
        altered[1]=replace(altered[1],stack=(-19500,27900))
        with self.assertRaisesRegex(ValueError,"Port geometry"):
            e.check_interfaces(altered)

    def test_layer_and_via_sensitivity(self):
        base,lower,more,wide,gap,strict,larger,large=e.stress()
        self.assertEqual(lower["deficit_per_stack"],640)
        self.assertEqual(base["fixed_offsets_spacing_margin_um"],1)
        self.assertEqual(more["repack_upper_bound"],3200)
        self.assertEqual(gap["fixed_offsets_spacing_margin_um"],0)
        self.assertFalse(larger["fixed_assignment_fits"])
        self.assertLess(larger["fixed_offsets_spacing_margin_um"],0)
        self.assertEqual(large["deficit_per_stack"],1280)

    def test_svg_and_csv(self):
        a=e.artifacts(self.result)
        root=ElementTree.fromstring(a["escape.svg"])
        self.assertTrue(root.tag.endswith("svg"))
        self.assertEqual(len(a["stacks.csv"].splitlines()),13)


if __name__=="__main__":
    unittest.main()
