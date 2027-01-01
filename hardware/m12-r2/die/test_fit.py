"""Independent checks on R2 coordinates, capacities and negative examples."""
from collections import Counter
import csv
import hashlib
from itertools import combinations
import json
import unittest
import xml.etree.ElementTree as ET
import fit as f


def read(name):
    with (f.ROOT/name).open(encoding='utf-8',newline='') as fp:
        return list(csv.DictReader(fp))


class Geometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.floor=read('floorplan.csv')
        cls.pkg={r['ref']:r for r in read('package.csv')}
        cls.results=json.loads((f.ROOT/'results.json').read_text())
        cls.ports=read('interfaces.csv')

    def test_primary_package(self):
        self.assertEqual(len(self.pkg),18)
        self.assertEqual(Counter(r['kind'] for r in self.pkg.values()),
                         dict(substrate=1,interposer=1,logic=4,memory=12))
        solids=[]
        for r in self.pkg.values():
            x,y,w,h=[float(r[k]) for k in ('x','y','width','depth')]
            if r['ref']=='SUB':
                self.assertEqual((x,y,w,h),(0,0,100,100))
            elif r['ref']=='INT':
                self.assertEqual((x,y,w,h),(0,0,74,70))
            else:
                self.assertLessEqual(abs(x)+w/2,36)
                self.assertLessEqual(abs(y)+h/2,34)
                if r['kind']=='logic':
                    self.assertEqual((abs(x),abs(y),w,h),(12,11,22,20))
                else:
                    self.assertEqual((w,h),(12,12))
                    self.assertEqual((abs(x),abs(y)),[(6.5,28),(19.5,28),(30,8)][int(r['ref'][1:])%3])
                solids.append((x,y,w,h))
        for (x,y,w,h),(a,b,c,d) in combinations(solids,2):
            self.assertGreaterEqual(max(abs(x-a)-(w+c)/2,abs(y-b)-(h+d)/2),1)

    def test_all_rectangles(self):
        for q in range(4):
            rows=[r for r in self.floor if r['die']==f'Q{q}']
            self.assertEqual(len({r['name'] for r in rows}),1170)
            bounds=[]
            for r in rows:
                x,y,w,h=[float(r[k]) for k in ('x','y','w','h')]
                self.assertGreater(min(w,h),0)
                self.assertGreaterEqual(min(x,y),.3-1e-8)
                self.assertLessEqual(x+w,21.7+1e-8)
                self.assertLessEqual(y+h,19.7+1e-8)
                self.assertAlmostEqual(w*h,float(r['area_mm2']))
                self.assertAlmostEqual(x+w/2+(-23 if q%2==0 else 1),float(r['package_center_x_mm']))
                self.assertAlmostEqual(y+h/2+(1 if q<2 else -21),float(r['package_center_y_mm']))
                bounds.append((x,y,x+w,y+h))
            for a,b in combinations(bounds,2):
                if a[0]<b[2]-1e-8 and b[0]<a[2]-1e-8 and a[1]<b[3]-1e-8 and b[1]<a[3]-1e-8:
                    self.fail(f'overlap {a} {b}')
            self.assertAlmostEqual(sum(float(r['area_mm2']) for r in rows),386.52,places=5)
        self.assertAlmostEqual(sum(self.results['per_die_area_mm2'].values()),440)
        self.assertEqual(self.results['per_die_area_mm2']['unassigned_interior'],28.64)
        self.assertEqual(self.results['per_die_area_mm2']['seal'],24.84)

    def test_tiles_and_state(self):
        tile_rows=read('tiles.csv')
        self.assertEqual(len(tile_rows),256)
        for t in tile_rows:
            q=int(t['die'][1])
            i=int(t['core'][1:])
            x=[3.815,5.805,7.795,9.785,12.415,14.405,16.395,18.385][i%8]
            y=[3.49,5.23,6.97,8.71,11.09,12.83,14.57,16.31][i//8]
            self.assertAlmostEqual(float(t['x_mm']),22-x if q%2 else x)
            self.assertAlmostEqual(float(t['y_mm']),20-y if q>=2 else y)
            blocks=[r for r in self.floor if r['die']==t['die'] and r['name'].startswith(t['core']+'_')]
            self.assertEqual(len(blocks),17)
            self.assertAlmostEqual(sum(float(r['area_mm2']) for r in blocks),1.83*1.58)
            self.assertEqual({r['name'][4:] for r in blocks if r['kind']=='accum'},{'A00','A01','A10','A11'})
            for r in blocks:
                if r['kind']=='accum':
                    self.assertAlmostEqual(float(r['area_mm2']),8192*3/1e6/.65)
                self.assertLessEqual(abs(float(t['x_mm'])-float(r['center_x_mm']))+float(r['w'])/2,.91500001)
                self.assertLessEqual(abs(float(t['y_mm'])-float(r['center_y_mm']))+float(r['h'])/2,.79000001)

    def test_bank_instances_and_r1_parity(self):
        # Frozen SHA-256 fingerprints of R1's complete organization and local placement.
        for name,digest in [('banks.csv','afc506e106e6fc2197a416283348090f8261fe38263c64e9f59eda9dd200d434'),
                            ('sram.csv','23f07fe5d8991bdf0353cba748ba16cdd22dfb50b1c6c9190a70ca2d301b3823')]:
            self.assertEqual(hashlib.sha256((f.ROOT/name).read_bytes()).hexdigest(),digest)
        parents={(r['die'],r['name']):r for r in self.floor}
        count=0
        for b in f.expanded_banks():
            parent=parents[b['die'],b['core']+'_'+b['kind']]
            for k,dim in [('x','w'),('y','h')]:
                self.assertGreaterEqual(b[k],float(parent[k]))
                self.assertLessEqual(b[k]+b[dim],float(parent[k])+float(parent[dim]))
            count+=1
        self.assertEqual(count,48640)
        bits=sum(int(r['banks'])*int(r['physical_rows'])*72 for r in read('sram.csv'))*64
        self.assertEqual(bits,607104000)

    def test_masks_and_links(self):
        index={(r['die'],r['name']):r for r in self.floor}
        for r in self.floor:
            q=int(r['die'][1])
            peer=index[f'Q{3-q}',r['name']]
            self.assertEqual(peer['mask'],r['mask'])
            self.assertEqual(abs(int(peer['rotation_deg'])-int(r['rotation_deg'])),180)
            for k in ('package_center_x_mm','package_center_y_mm'):
                self.assertAlmostEqual(float(r[k]),-float(peer[k]))
        self.assertEqual(len(self.ports),24)
        self.assertEqual(sum(r['active']=='True' for r in self.ports),21)
        self.assertEqual([r['die'] for r in self.ports if r['port']=='HOST' and r['active']=='True'],['Q2'])
        hbm=[]
        for r in self.ports:
            rect=index[r['die'],r['port']]
            self.assertEqual((r['x_mm'],r['y_mm']),(rect['package_center_x_mm'],rect['package_center_y_mm']))
            if r['port'] in ('H0','H1','H2'):
                hbm.append(r['destination'])
                self.assertEqual(float(r['L1_mm']),10.2 if r['port']=='H1' else 8.2)
                self.assertEqual(r['destination'],f"H{3*int(r['die'][1])+int(r['port'][1]):02d}")
            elif r['port'].startswith('D'):
                peer=index[r['destination'],r['port']]
                self.assertEqual((r['target_x_mm'],r['target_y_mm']),(peer['package_center_x_mm'],peer['package_center_y_mm']))
                self.assertEqual(float(r['L1_mm']),4.2)
        self.assertEqual(len(set(hbm)),12)
        self.assertEqual(self.results['host_center_L1_mm'],111.25)

    def test_negative_geometry(self):
        self.assertFalse(f.geometry(22,70)['contained_no_overlap'])
        self.assertEqual(f.geometry(22,70)['rim_x_mm'],-1)
        self.assertFalse(f.geometry(21,70)['reference_clearances'])
        self.assertTrue(f.geometry(21,72)['reference_clearances'])
        self.assertFalse(f.geometry(gap=-.01)['contained_no_overlap'])
        self.assertFalse(f.geometry(side_gap=-.1)['contained_no_overlap'])
        self.assertFalse(f.geometry(interposer=101)['contained_no_overlap'])
        a=f.Rect('one','test',0,0,1,1)
        with self.assertRaisesRegex(ValueError,'overlaps'):
            f.check([a,a],a)
        with self.assertRaisesRegex(ValueError,'outside'):
            f.check([f.Rect('bad','test',.001,0,1,1)],a)

    def test_bounds_and_failures(self):
        self.assertTrue(f.edge(hbm_w=9.4)['outline_ok'])
        self.assertFalse(f.edge(hbm_w=9.41)['outline_ok'])
        self.assertTrue(f.edge(recenter=True,hbm_w=9.7)['outline_ok'])
        self.assertFalse(f.edge(recenter=True,hbm_w=9.71)['outline_ok'])
        self.assertFalse(f.edge(hbm_d=2.1)['outline_ok'])
        self.assertFalse(f.edge(layers=2)['HBM_escape_screen'])
        self.assertFalse(f.edge(bump_um=60)['HBM_escape_screen'])
        self.assertEqual(f.edge()['HBM_track_margin'],365)
        self.assertAlmostEqual(f.core(width=20,acc_um2=0,feed_mm2=0)['residual_mm2'],.160124412)
        self.assertFalse(f.core(width=20)['fits_tile'])
        self.assertFalse(f.core(util=.55)['fits_tile'])
        self.assertFalse(f.core(acc_um2=10)['fits_tile'])
        self.assertTrue(f.core(mac_um2=400)['fits_tile'])
        self.assertAlmostEqual(f.core(acc_um2=f.core()['max_acc_um2'])['residual_mm2'],0)
        self.assertFalse(f.core(mac_um2=450)['fits_tile'])

    def test_sweeps_and_svg(self):
        self.assertFalse(self.results['signoff'])
        self.assertEqual(len(read('sweep.csv')),324)
        self.assertEqual(len(read('edge_sweep.csv')),288)
        self.assertEqual(sum(r['fits_tile']=='True' for r in read('sweep.csv')),111)
        self.assertEqual(sum(all(r[k]=='True' for k in ('outline_ok','HBM_escape_screen',
                           'link_escape_screen','host_escape_screen')) for r in read('edge_sweep.csv')),18)
        self.assertEqual(ET.parse(f.ROOT/'floorplan.svg').getroot().attrib['viewBox'],'0 0 1720 1230')


if __name__=='__main__':
    unittest.main()
