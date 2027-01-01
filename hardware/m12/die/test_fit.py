"""Regression and negative tests of the geometric and arithmetic screens."""
import csv
from collections import Counter
import json
from itertools import combinations
import unittest
import xml.etree.ElementTree as ET
import fit as f


def read(name):
    with (f.ROOT/name).open(encoding='utf-8', newline='') as fp:
        return list(csv.DictReader(fp))


class TestDie(unittest.TestCase):
    def test_delivered_coordinates(self):
        rows = read('floorplan.csv')
        for q in range(4):
            die = [r for r in rows if r['die']==f'Q{q}']
            self.assertEqual(len(die),848)
            self.assertEqual(len({r['name'] for r in die}),848)
            self.assertEqual(Counter(r['kind'] for r in die)['tensor'],128)
            self.assertEqual(Counter(r['kind'] for r in die)['L2'],64)
            self.assertEqual(Counter(r['kind'] for r in die)['HBM'],3)
            self.assertEqual(Counter(r['kind'] for r in die)['link'],2)
            bounds=[]
            for r in die:
                x,y,w,h = (float(r[k]) for k in ('x','y','w','h'))
                self.assertGreaterEqual(min(x,y),.3-1e-8)
                self.assertLessEqual(max(x+w,y+h),19.7+1e-8)
                self.assertGreater(min(w,h),0.)
                self.assertAlmostEqual(w*h,float(r['area_mm2']))
                bounds.append((x,y,x+w,y+h))
            # Independent brute force on serialized coordinates.
            for a,b in combinations(bounds,2):
                if (a[0]<b[2]-1e-8 and b[0]<a[2]-1e-8 and
                    a[1]<b[3]-1e-8 and b[1]<a[3]-1e-8):
                    self.fail(f'overlap {a} {b}')
            self.assertAlmostEqual(sum(float(r['area_mm2']) for r in die),354.2,places=5)

    def test_bad_geometry_rejected(self):
        box=f.Rect('outer','frame',0,0,1,1)
        with self.assertRaisesRegex(ValueError,'overlaps'):
            f.check([box,box],box)
        with self.assertRaisesRegex(ValueError,'outside'):
            f.check([f.Rect('illegal','bad',.1,.1,1,1)],box)
        self.assertFalse(f.edge(hbm_w=9.01)['outline_ok'])
        self.assertFalse(f.edge(hbm_d=2.1)['outline_ok'])
        self.assertFalse(f.edge(link_w=11)['outline_ok'])

    def test_bank_capacity(self):
        rows=read('sram.csv')
        self.assertEqual([int(r['payload_KiB'])*64//1024 for r in rows[:3]],[16,8,32])
        for r in rows:
            self.assertEqual(int(r['banks'])*int(r['words'])*8,int(r['payload_KiB'])*1024)
            self.assertEqual(int(r['physical_rows'])*int(r['banks'])*72,int(r['stored_bits']))
        self.assertEqual(sum(int(r['stored_bits']) for r in rows)*64,607104000)
        banks=read('banks.csv')
        for r in rows:
            part=[b for b in banks if b['kind']==r['kind']]
            self.assertEqual(len(part),int(r['banks']))
            area=sum(float(b['w'])*float(b['h']) for b in part)
            self.assertAlmostEqual(area/.85,float(r['footprint_mm2']),places=7)

    def test_expanded_instances(self):
        parents={(r['die'],r['name']):r for r in read('floorplan.csv')}
        count=0
        for b in f.expanded_banks():
            bname=b['core']+'_'+b['kind']
            r=parents[b['die'],bname]
            for k,dim in [('x','w'),('y','h')]:
                self.assertGreaterEqual(b[k],float(r[k]))
                self.assertLessEqual(b[k]+b[dim],float(r[k])+float(r[dim]))
            count+=1
        self.assertEqual(count,48640)

    def test_handedness(self):
        for a,b in [(0,3),(1,2)]:
            for one,two in zip(f.design(a),f.design(b),strict=True):
                self.assertEqual(one.name,two.name)
                self.assertAlmostEqual(one.x+two.x+two.w,20)
                self.assertAlmostEqual(one.y+two.y+two.h,20)

    def test_interfaces(self):
        ports=read('interfaces.csv')
        self.assertEqual(sorted(r['destination'] for r in ports if r['destination'].startswith('H0')
                                or r['destination'].startswith('H1')),[f'H{i:02d}' for i in range(12)])
        self.assertEqual([r['die'] for r in ports if r['port']=='HOST' and r['active']=='True'],['Q2'])
        active=next(r for r in ports if r['port']=='HOST' and r['active']=='True')
        self.assertEqual(float(active['L1_mm']),109.25)
        for r in ports:
            if not r['port'].startswith('D'):
                continue
            peer=next(p for p in ports if p['die']==r['destination'] and p['port']==r['port'])
            self.assertEqual(r['die'],peer['destination'])
            self.assertEqual(r['target_x_mm'],peer['x_mm'])
            self.assertEqual(r['target_y_mm'],peer['y_mm'])
            self.assertEqual(float(r['L1_mm']),4.2)
        proxy=[r for r in read('reach.csv') if r['trial_limit_mm']=='10' and float(r['stretch'])==1]
        self.assertEqual(sum(r['passes_proxy']=='False' for r in proxy),4)

    def test_sensitivity(self):
        self.assertTrue(f.core()['fits_tile'])
        for k in ({'density':.75},{'mac_um2':400},{'util':.55},{'rf_copies':2}):
            self.assertFalse(f.core(**k)['fits_tile'])
        self.assertAlmostEqual(f.core(mac_um2=f.core()['mac_ceiling_um2'])['residual_mm2'],0)
        self.assertEqual(f.edge()['HBM_tracks'],2925)
        self.assertEqual(f.edge(layers=2)['HBM_track_margin'],-610)
        self.assertFalse(f.edge(bump_um=60)['HBM_escape_screen'])
        self.assertEqual(f.edge()['link_wires'],1240)
        self.assertEqual(f.edge()['edge_slack_mm'],0)
        self.assertTrue(f.edge()['outline_ok'])

    def test_results(self):
        doc=json.loads((f.ROOT/'results.json').read_text())
        self.assertFalse(doc['signoff'])
        self.assertAlmostEqual(sum(doc['per_die_area_mm2'].values()),400)
        self.assertEqual(len(read('sweep.csv')),288)
        self.assertEqual(len(read('edge_sweep.csv')),648)
        self.assertEqual(sum(r['fits_tile']=='True' for r in read('sweep.csv')),79)
        self.assertEqual(sum(all(r[k]=='True' for k in ('outline_ok','HBM_escape_screen',
                           'link_escape_screen','host_escape_screen')) for r in read('edge_sweep.csv')),105)
        self.assertEqual(len(read('relief.csv')),18)
        self.assertEqual(ET.parse(f.ROOT/'floorplan.svg').getroot().attrib['viewBox'],'0 0 1600 1140')


if __name__=='__main__':
    unittest.main()
