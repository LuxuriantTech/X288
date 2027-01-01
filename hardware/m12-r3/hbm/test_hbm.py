"""Independent dimensional checks on saved results and deliberate failures."""
from collections import Counter
import csv
import hashlib
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

import geometry as g
import routing as r

HERE = Path(__file__).resolve().parent


def expected_point(s, side, col, row):
    x,y = s["memory_um" if side else "logic_um"]
    u = 45*(col-99.5)
    v = 45*(19.5-row)*(1-2*side)
    if s["port"]=="H2":
        u,v = v,u
    return (x+u*(1 if x>0 else -1)*(1 if s["port"]=="H2" else -1),y+v*(1 if y>0 else -1))


def near_segment(point,a,b):
    # Independent clamped projection test. Return squared distance.
    p,q = point
    x,y = a
    X,Y = b
    cx = min(max(p,min(x,X)),max(x,X))
    cy = min(max(q,min(y,Y)),max(y,Y))
    return (p-cx)**2+(q-cy)**2


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.variants = json.loads((HERE/"results.json").read_text(encoding="utf-8"))["variants"]
        cls.main = cls.variants["minimum_common"]
        cls.h1 = cls.main["stacks"][1]

    def test_offsets_and_slack(self):
        for key,a,b,cap,spacing,rim,distance,steps in (
             ("r2",0,0,0,2000,310,10200,0),("side_only",0,150,200,2000,310,10200,0),
             ("minimum_common",50,150,300,1900,305,10250,10240),
             ("recentered",200,150,300,1600,335,10400,51200)):
            p = self.variants[key]
            self.assertEqual(p["q0_shift_um"],[-a,a,b])
            self.assertEqual(p["common_residual_um"],cap)
            self.assertEqual(p["H2_residual_um"],2*min(b,300-b))
            self.assertEqual(p["changed_signal_column_steps"],steps)
            self.assertEqual(p["minimum_corridor_gap_um"],spacing)
            self.assertEqual(p["min_memory_rim_um"],rim)
            self.assertEqual(p["max_centre_L1_um"],distance)
            for i,s in enumerate(p["stacks"]):
                x,y = ((-6500-a,19800),(-17500+a,19800),(-21800,8000+b))[i%3]
                if (i//3)%2:
                    x = -x
                if i>=6:
                    y = -y
                self.assertEqual(s["logic_um"],[x,y])
                self.assertEqual(s["memory_first"],38 if i%3==1 else 20)
                self.assertEqual(s["logic_first"],20-(steps//10240) if i%3==1 else 20)
                self.assertEqual(s["metrics"]["length_histogram_um"],{"8089":1280,"8283":1280})

    def test_inventory(self):
        for p in self.variants.values():
            self.assertEqual((p["reservations_checked"],p["guarded_reservations_checked"],p["overlaps"]),(4680,4680,0))
            self.assertEqual((p["reserved_ports"],p["active_ports"],len(p["die_links"]),p["host"]),(24,21,4,"Q2"))
            self.assertEqual((p["matched_controllers"],p["corridor_pairs"],p["local_pairs"]),(12,66,46080))
            self.assertEqual((p["planar_signals"],p["signal_endpoints"],p["segments"],p["sites"]),(30720,61440,92160,192000))
            self.assertEqual(p["length_histogram_um"],{"8089":15360,"8283":15360})
            self.assertEqual(p["tracks"],{str(i):7680 for i in range(1,5)})
            self.assertEqual((p["min_trace_gap_um"],p["min_trace_via_bound_um"]),(4,5.5))

    def test_original_r2_bytes(self):
        # Digests from the original R2 escape.py expansion with LF endings.
        known = {"sites.csv":"1d0a2fed7d2aa29662e7735a21c28b52c9820d44367940bc14d0e0febcab3b23",
                 "routes.csv":"875c6af546b1392cb2d93c921f67621a61f5c53736b6eab6935fc1e295f269a1"}
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"r2"
            r.expand(self.variants["r2"],out)
            for name,digest in known.items():
                self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(),digest)

    def test_exported_endpoints(self):
        # Parse independently from disk. Match every signal at both ends by
        # channel and lane. Reconstruct the local row and column arithmetic.
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"expansion"
            r.expand(self.main,out)
            positions,signals = set(),{}
            with (out/"sites.csv").open(newline="",encoding="utf-8") as f:
                rows = csv.reader(f)
                next(rows)
                for name,side,c,row,x,y,ch,kind,lane in rows:
                    s = self.main["stacks"][int(name[1:])]
                    xy = float(x),float(y)
                    self.assertEqual(xy,expected_point(s,{"logic":0,"memory":1}[side],int(c),int(row)))
                    positions.add(xy)
                    if ch:
                        signals[name,side,ch,kind,lane] = (int(c),int(row),xy)
            self.assertEqual((len(positions),len(signals)),(192000,61440))
            histogram = Counter()
            with (out/"routes.csv").open(newline="",encoding="utf-8") as f:
                rows = csv.reader(f)
                next(rows)
                for name,ch,kind,lane,level,sc,sr,dc,dr,*coords in rows:
                    declared = float(coords.pop())
                    xy = list(map(float,coords))
                    vertices = list(zip(xy[::2],xy[1::2]))
                    self.assertEqual(signals.pop((name,"logic",ch,kind,lane)), (int(sc),int(sr),vertices[0]))
                    self.assertEqual(signals.pop((name,"memory",ch,kind,lane)), (int(dc),int(dr),vertices[-1]))
                    h1 = int(name[1:])%3==1
                    k = 5*int(ch)+(4 if kind=="AUX" else int(lane)//16)
                    j = int(lane)%16
                    self.assertEqual((int(sc),int(dc)),((19 if h1 else 20)+k,(38 if h1 else 20)+k))
                    self.assertEqual((int(sr),int(dr),int(level)),(4+2*j,32-4*(j//2)+2*(j%2),1+j//4))
                    length = sum(abs(a-c)+abs(b-d) for (a,b),(c,d) in zip(vertices,vertices[1:]))
                    self.assertEqual(declared,length)
                    histogram[length]+=1
            self.assertFalse(signals)
            self.assertEqual(histogram,{8089:15360,8283:15360})

    def test_obstacles(self):
        # Both endpoints of adjacent H1 columns. Enumerate every row and
        # neighbouring via instead of using the generator's spacing bound.
        for side in (0,1):
            start = (19,38)[side]
            obstacles = [expected_point(self.h1,side,c,rw) for c in range(start-1,start+3) for rw in range(40)]
            for col,j in product(range(2),range(16)):
                pts = r.route(self.h1,col,j)[2]
                bound = min(near_segment(v,a,b) for a,b in zip(pts,pts[1:]) for v in obstacles if v not in pts[::3])
                self.assertEqual(bound, (19 if j%2 else 12)**2)

    def test_optimum_and_rejections(self):
        # Maximum simultaneous growth demands 350 um on both sides of H2.
        self.assertEqual([x for x in range(-500,501) if 200+x>=350 and 500-x>=350],[150])
        self.assertEqual(min(x for x in range(500) if 1000+x>=700+350),50)
        for offset,k in ((2000,18),(2050,19),(2200,23)):
            shifts = [(abs(a-20)+abs(b-38),a,b) for a,b in product(range(2,39),repeat=2)
                      if abs(offset+45*(a-b))<=1200]
            self.assertEqual(min(shifts),(k-18,38-k,38))
        with self.assertRaisesRegex(ValueError,"column assignment"):
            r.select(2200,38,spare=0,fixed=True)
        with self.assertRaisesRegex(ValueError,"column assignment"):
            r.select(2050,38,spare=2,fixed=True)
        with self.assertRaisesRegex(ValueError,"end clearance"):
            g.layout(g.load(),(0,0,-1))

    def test_broken_mappings(self):
        data = g.load()
        data[2]["Q0","DX"]["destination"] = "Q2"
        with self.assertRaisesRegex(ValueError,"reciprocity"):
            g.layout(data,(-50,50,150))
        data = g.load()
        data[0]["MC2"] = (2100,2501,2700,11500)
        with self.assertRaisesRegex(ValueError,"controller match"):
            g.layout(data,(-50,50,150))
        data = g.load()
        data[0]["MC0"] = (12000,17200,21000,17901)
        with self.assertRaisesRegex(ValueError,"overlap"):
            g.layout(data,(-50,50,150))
        stacks = self.main["stacks"].copy()
        stacks[0] = self.h1
        with self.assertRaisesRegex(ValueError,"corridor collision"):
            r.check_corridors(stacks,data[1])

    def test_spacing_and_layer_failures(self):
        for kwargs,reason in ((dict(offsets=(-19,-12,19,12)),"spacing"),(dict(via=16),"spacing"),(dict(layers=3),"layer")):
            with self.assertRaisesRegex(ValueError,reason):
                r.check_stack(self.h1,**kwargs)
        with self.assertRaisesRegex(ValueError,"alignment"):
            r.check_stack(dict(self.h1,memory_first=37))

    def test_figure(self):
        root = ElementTree.parse(HERE/"comparison.svg").getroot()
        self.assertTrue(root.tag.endswith("svg"))
        self.assertIn("19–178","".join(root.itertext()))


if __name__=="__main__":
    unittest.main()
