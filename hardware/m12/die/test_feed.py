"""Independent invariants and injected failures for M12 tile reuse."""
from collections import Counter
import csv
import json
from unittest.mock import patch
import unittest
import feed as g


def rows(name):
    with (g.ROOT/name).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


class Reuse(unittest.TestCase):
    def test_interface_cardinality_and_area(self):
        placed=rows('floorplan.csv')
        ports=rows('interfaces.csv')
        self.assertEqual(len(ports),24)
        self.assertEqual(sum(r['active']=='True' for r in ports),21)
        self.assertEqual(len({r['destination'] for r in ports if r['port'] in ('H0','H1','H2')}),12)
        self.assertEqual(len({tuple(sorted([r['die'],r['destination']])) for r in ports
                              if r['port'] in ('DX','DY')}),4)
        for q in range(4):
            die=[r for r in placed if r['die']==f'Q{q}']
            self.assertEqual({r['port'] for r in ports if r['die']==f'Q{q}'},
                             {r['name'] for r in die if r['kind'] in ('HBM','link','host')})
            kinds=Counter(r['kind'] for r in die)
            self.assertEqual([kinds[x] for x in ('HBM','controller','link','adapter','host')],[3,3,2,2,1])
            mm2=sum(float(r['w'])*float(r['h']) for r in die)
            self.assertAlmostEqual(mm2+22.16+400-19.4**2,400,places=5)
            self.assertAlmostEqual(sum(float(r['area_mm2']) for r in die if r['kind']=='margin'),
                                   64*(1.58**2-.6538140497143738-1.0936/.65),places=6)

    def test_placed_banks(self):
        placed={r['kind']:r for r in rows('sram.csv')}
        for name,(n,depth,read,write) in g.SPEC.items():
            r=placed[name]
            self.assertEqual((int(r['banks']),int(r['words'])),(n,depth))
            self.assertEqual(r['ports'],'1RW' if name=='L2' else f'{read}R{write}W')
        self.assertEqual(g.bf16(1),0x3f80)
        self.assertEqual(g.decode(0xbf80),-1)
        with self.assertRaises(ValueError):
            g.bf16(1.001)

    def test_schedule(self):
        saved=json.loads((g.ROOT/'feed.json').read_text())
        self.assertEqual(saved,g.study())
        self.assertEqual(len({s['fp32_le_sha256'] for s in saved['schedules']}),1)
        for s in [*saved['schedules'],g.run(2,2027)]:
            self.assertEqual(s['issues_per_pipe'],[512,512])
            self.assertEqual(s['macs'],2*512*1024)
            self.assertEqual(s['results'],16384)
            self.assertEqual(s['max_abs_error'],0)
            self.assertEqual(s['total_ticks'],256+512+128+512*s['feedback_ticks']+16)
            self.assertEqual(s['total_words'],dict(L2_R=5120,L2_W=8192,shared_W=4096,
                panel_W=1024,panel_R=1024,RF_W=1024,RF_R=8192,shared_R=16384))

    def test_bad_ports(self):
        p=g.Ports()
        p.write('L2',0,0,(1,2))
        with self.assertRaisesRegex(ValueError,'port conflict'):
            p.read('L2',0,0)
        with self.assertRaisesRegex(ValueError,'out of range'):
            p.write('RF',0,256,())
        p.write('shared',3,4,())
        with self.assertRaisesRegex(ValueError,'port conflict'):
            p.write('shared',3,5,())

    def test_bad_panel_data(self):
        initialize=g.initial_l2
        def corrupt(p,a,b):
            initialize(p,a,b)
            p.mem['L2'][0][0]=(g.bf16(16.),)*4
        with patch.object(g,'initial_l2',corrupt),self.assertRaisesRegex(ValueError,'GEMM mismatch'):
            g.run()


if __name__=='__main__':
    unittest.main()
