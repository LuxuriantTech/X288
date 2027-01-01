"""M12 parametric rectangle reservations. No vendor design rules or technology files."""
import argparse
import csv
from collections import Counter
from dataclasses import dataclass, asdict, replace
from itertools import product
import json
from math import ceil, floor, sqrt, log
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parent
ANCHOR = 38.1  # Chang et al., 2025, Mb/mm^2. Use decimal Mb throughout.
# Class, banks/core, words/bank, assumed ports, fraction of reference density
SRAM = [
    ('RF', 128, 256, '2R1W', .24), ('shared', 32, 512, '1R1W', .45),
    ('L2', 16, 4096, '1RW', .75), ('tags', 4, 1024, '1RW', .55),
    ('Icache', 4, 1024, '1RW', .55), ('L1', 4, 1024, '1RW', .55),
    ('panel', 2, 1024, '1R1W', .40)]
BASE = dict(density=1., util=.65, mac_um2=300, vector_um2=1400, other_mm2=.30,
            spare=.02, check=8, pack=.85, rf_copies=1, channel=.16)
EDGE = dict(hbm_w=9., hbm_d=1.8, link_w=10., link_d=1.6, seal=.3,
            corner=.4, gap=.6, bump_um=45, signal_fraction=.5,
            track_um=6, layers=3, track_fill=.65, lane_gbps=32, goodput=.90)
TARGET = json.loads((ROOT/'target.json').read_text())
with (ROOT/'M12-zones.csv').open(encoding='utf-8-sig', newline='') as f:
    ZONES = {r['ref']: tuple(float(r[k]) for k in ('x','y','width','depth'))
             for r in csv.DictReader(f) if r['kind'] in ('logic','memory','io')}


def storage(p):
    rows = []
    for name, n, words, ports, derate in SRAM:
        count = n * (p['rf_copies'] if name == 'RF' else 1)
        physical = words + ceil(words * p['spare'])
        bits = count * physical * (64 + p['check'])
        density = ANCHOR * derate * p['density']
        rows.append(dict(kind=name, banks=count, words=words, physical_rows=physical,
                         ports=ports, payload_KiB=n*words//128, stored_bits=bits,
                         density_Mbpsqmm=density, footprint_mm2=bits/1e6/density/p['pack']))
    return rows


def core(**mods):
    p = BASE | mods
    rows = storage(p)
    sram = sum(r['footprint_mm2'] for r in rows)
    side = (14.4-.8-6*p['channel'])/8
    # Vector, tensor and all other logic are trial cell areas before utilization.
    fixed = 128*p['vector_um2']/1e6 + p['other_mm2']
    cells = 2048*p['mac_um2']/1e6 + fixed
    limit = (side**2-sram)*p['util']
    return dict(**p, tile_side_mm=side, storage_mm2=sram, cell_demand_mm2=cells,
                cell_ceiling_mm2=limit, mac_ceiling_um2=(limit-fixed)*1e6/2048,
                min_util=cells/(side**2-sram) if sram<side**2 else None,
                residual_mm2=side**2-sram-cells/p['util'], fits_tile=cells<=limit)


@dataclass(frozen=True)
class Rect:
    name: str
    kind: str
    x: float
    y: float
    w: float
    h: float

    @property
    def area(self):
        return self.w*self.h

    @property
    def center(self):
        return (self.x+self.w/2, self.y+self.h/2)

    def orient(self, q):
        # A and B have separate masks. Only rotation is allowed after fabrication.
        return replace(self, x=20-self.x-self.w if q in (1,3) else self.x,
                       y=20-self.y-self.h if q in (2,3) else self.y)

    def within(self, frame):
        return (min(self.w,self.h)>0 and self.x>=frame.x-1e-8 and self.y>=frame.y-1e-8
                and self.x+self.w<=frame.x+frame.w+1e-8 and self.y+self.h<=frame.y+frame.h+1e-8)


def check(rectangles, frame):
    active = []
    for r in sorted(rectangles, key=lambda e:e.x):
        if not r.within(frame):
            raise ValueError(f'{r.name} outside {frame.name}')
        active = [a for a in active if a.x+a.w > r.x+1e-8]
        for a in active:
            if min(a.y+a.h,r.y+r.h) > max(a.y,r.y)+1e-8:
                raise ValueError(f'{a.name} overlaps {r.name}')
        active.append(r)


def perimeter(p):
    s, h, d = p['seal'], p['hbm_w'], p['hbm_d']
    w, t = p['link_w'], p['link_d']
    out = []
    for i, x in enumerate((10+p['gap']/2, 10-p['gap']/2-h)):
        out.extend([Rect(f'H{i}', 'HBM', x,20-s-d,h,d),
                    Rect(f'MC{i}', 'controller', x,20-s-d-.6,h,.6)])
    return out + [
        Rect('H2','HBM',s,7-h/2,d,h), Rect('MC2','controller',s+d,7-h/2,.6,h),
        Rect('HOST','host',s,12,2.4,4.5),
        Rect('DX','link',20-s-t,10-w/2,t,w),Rect('DY','link',10-w/2,s,w,t),
        Rect('CX','adapter',20-s-t-.6,10-w/2,.6,w),Rect('CY','adapter',10-w/2,s+t,w,.6),
        Rect('BOOT','uncore',.3,.3,2.4,2.),Rect('DMA','uncore',2.9,.3,1.9,2.2),
        Rect('PTW','uncore',15.2,.3,2.1,2.2),Rect('PLL','uncore',17.5,2.7,2.2,2.1),
        Rect('CMD','uncore',17.5,15.2,2.2,1.9),Rect('DFT','uncore',17.5,.3,2.2,2.2)]


def pitch(t):
    return 8*t+6*BASE['channel']+.8


def axis(i,t):
    return i*t+min(i,3)*.16+max(i-4,0)*.16+(.8 if i>=4 else 0)


def center_blocks():
    # Physical routing and power lanes run across the tile array.
    t = core()['tile_side_mm']
    out = []
    for i in range(7):
        x = axis(i,t)+t
        g = .8 if i==3 else .16
        kind = 'NoC_PDN' if i==3 else 'routing'
        out.append(Rect(f'V{i}',kind,2.9+x,2.7,g,pitch(t)))
        for j in range(8):
            out.append(Rect(f'R{i}_{j}',kind,2.9+axis(j,t),2.7+x,t,g))
    return out


def tile():
    p = core()
    side, area = p['tile_side_mm'],p['storage_mm2']
    width, y = area/side,0
    blocks, banks = [], []
    for r in storage(BASE):
        h = r['footprint_mm2']/width
        name, n = r['kind'],r['banks']
        parent = Rect(name,name,0,y,width,h)
        blocks.append(parent)
        cols = min((i for i in range(1,n+1) if n%i==0),
                   key=lambda i:abs(log((width/i)/(h/(n//i)))))
        bw, bh = width/cols,h/(n//cols)
        scale = sqrt(BASE['pack'])
        cells = [Rect(f'{name}{i:03d}',name,(i%cols+(1-scale)/2)*bw,
                      y+(i//cols+(1-scale)/2)*bh,bw*scale,bh*scale) for i in range(n)]
        check(cells,parent)
        banks.extend(cells)
        y += h
    y = 0
    for name, kind, cell in [('M0','tensor',1024*BASE['mac_um2']/1e6),
                             ('M1','tensor',1024*BASE['mac_um2']/1e6),
                             ('VEC','vector',128*BASE['vector_um2']/1e6),
                             ('CTL','control',BASE['other_mm2'])]:
        height = cell/BASE['util']/(side-width)
        blocks.append(Rect(name,kind,width,y,side-width,height))
        y += height
    blocks.append(Rect('FREE','margin',width,y,side-width,side-y))
    check(blocks,Rect('tile','frame',0,0,side,side))
    return blocks,banks


def design(q):
    blocks,banks = tile()
    side = core()['tile_side_mm']
    full = perimeter(EDGE)+center_blocks()
    for i in range(64):
        for r in blocks:
            full.append(replace(r, name=f'C{i:02d}_{r.name}',
                                x=r.x+2.9+axis(i%8,side),y=r.y+2.7+axis(i//8,side)))
    full = [r.orient(q) for r in full]
    check(full,Rect('seal interior','frame',.3,.3,19.4,19.4))
    return full


def route(kind, p):
    lanes = ceil(16000/(p['lane_gbps']*p['goodput']))
    # Additional sideband/clock/repair conductors are hypotheses.
    w, d, wires = {'HBM':(p['hbm_w'],p['hbm_d'],2048+512),
                   'link':(p['link_w'],p['link_d'],2*lanes+128),
                   'host':(4.5,2.4,16*2*2+32)}[kind]
    sites = floor(1000*w/p['bump_um'])*floor(1000*d/p['bump_um'])
    signals = floor(sites*p['signal_fraction'])
    per_layer = floor(floor(1000*w/p['track_um'])*p['track_fill'])
    return dict(wires=wires,bump_sites=sites,signal_sites=signals,
                minimum_layers=ceil(wires/per_layer),tracks=p['layers']*per_layer,
                signal_margin=signals-wires,track_margin=p['layers']*per_layer-wires,
                escape_screen=min(signals,p['layers']*per_layer)>=wires)


def edge(**mods):
    p = EDGE | mods
    inner = 20-2*(p['corner']+p['seal'])
    allowance = (inner-p['gap'])/2
    try:
        check(perimeter(p)+[Rect('array','array',2.9,2.7,14.4,14.4)],
              Rect('seal interior','frame',p['seal'],p['seal'],20-2*p['seal'],20-2*p['seal']))
        conflict = ''
    except ValueError as exc:
        conflict = str(exc)
    return dict(**p,hbm_limit_mm=allowance,edge_slack_mm=2*(allowance-p['hbm_w']),
                outline_ok=not conflict and p['hbm_w']<=allowance+1e-9,conflict=conflict,
                **{k+'_'+key:v for k in ('HBM','link','host') for key,v in route(k,p).items()})


def interfaces(q, full):
    x,y,_,_ = ZONES[f'Q{q}']
    for r in full:
        if r.kind not in ('HBM','link','host'):
            continue
        a,b = r.center
        gx,gy = a+x-10,b+y-10
        active = r.kind!='host' or q==2
        if r.kind=='HBM':
            dest = f'H{3*q+int(r.name[1]):02d}'
            tx,ty,_,_ = ZONES[dest]
        elif r.kind=='link':
            dest = f'Q{q^(1 if r.name=="DX" else 2)}'
            tx,ty = (-gx,gy) if r.name=='DX' else (gx,-gy)
        else:
            dest='HOST'
            tx,ty,_,_ = ZONES[dest]
        yield dict(die=f'Q{q}',port=r.name,destination=dest,active=active,x_mm=gx,y_mm=gy,
                   target_x_mm=tx if active else None,target_y_mm=ty if active else None,
                   direct_mm=((gx-tx)**2+(gy-ty)**2)**.5 if active else None,
                   L1_mm=abs(gx-tx)+abs(gy-ty) if active else None,**route(r.kind,EDGE))


def write_csv(path, rows):
    rows = iter(rows)
    first = next(rows)
    with path.open('w',newline='',encoding='utf-8') as f:
        out = csv.DictWriter(f, fieldnames=list(first),lineterminator='\n')
        out.writeheader()
        out.writerow(rounded(first))
        for row in rows:
            out.writerow(rounded(row))


def rounded(row):
    return {k:round(v,9) if isinstance(v,float) else v for k,v in row.items()}


def expanded_banks():
    # Keep one checked template in the release. Expand instances on demand.
    _, banks = tile()
    side = core()['tile_side_mm']
    for q in range(4):
        dx,dy,_,_ = ZONES[f'Q{q}']
        for i in range(64):
            for bank in banks:
                r = replace(bank, x=bank.x+2.9+axis(i%8,side),
                            y=bank.y+2.7+axis(i//8,side)).orient(q)
                yield dict(die=f'Q{q}',core=f'C{i:02d}',**asdict(r),
                           package_x_mm=dx-10+r.x, package_y_mm=dy-10+r.y)


def relief():
    # Fixed array lanes and all L2/tag macros retained. Area-only retiling bound.
    fixed = 64*sum(r['footprint_mm2'] for r in storage(BASE) if r['kind'] in ('L2','tags'))
    budget = 64*core()['tile_side_mm']**2
    for clusters,mac,copies in product((8,7,6),(300,400,500),(1,2)):
        c = core(mac_um2=mac,rf_copies=copies)
        variable = c['storage_mm2']-fixed/64 + c['cell_demand_mm2']/c['util']
        yield dict(clusters=clusters,cores=8*clusters,mac_um2=mac,rf_copies=copies,
                   retained_l2_slices=64,array_tile_area_mm2=budget,
                   spare_area_mm2=budget-fixed-8*clusters*variable)


def reach(ports):
    for p in ports:
        if not p['active']:
            continue
        limits = {'H':(8,10,12,15),'D':(3,5,7),'P':(100,140,170)}
        for stretch,limit in product((1.,1.2),limits['P' if p['port']=='HOST' else p['port'][0]]):
            demand = p['L1_mm']*stretch
            yield dict(die=p['die'],port=p['port'],target=p['destination'],
                       L1_mm=p['L1_mm'],stretch=stretch,trial_limit_mm=limit,
                       proxy_mm=demand,passes_proxy=demand<=limit+1e-8)


def emit(out):
    from drawing import svg
    if tuple(TARGET[k] for k in ('dies','cores','registers_MiB','shared_MiB','L2_MiB',
                                 'bf16_mac_slots_per_tick','fp32_lanes','matrix_pipes',
                                 'data_signals_per_die','channel_count')) != (4,256,64,32,128,524288,32768,512,6144,384):
        raise ValueError('M12 reference changed')
    layouts = [design(q) for q in range(4)]
    def records():
        for q,full in enumerate(layouts):
            x,y,w,h = ZONES[f'Q{q}']
            if (w,h)!=(20,20):
                raise ValueError('unexpected die dimensions')
            for r in full:
                yield dict(die=f'Q{q}',mask='ABBA'[q],rotation_deg=180*(q//2),
                           **asdict(r),area_mm2=r.area,package_x_mm=r.x+x-10,package_y_mm=r.y+y-10)
    write_csv(out/'floorplan.csv',records())
    blocks,banks = tile()
    write_csv(out/'banks.csv',(asdict(r) for r in banks))
    write_csv(out/'sram.csv',storage(BASE))
    ports = [p for q,full in enumerate(layouts) for p in interfaces(q,full)]
    write_csv(out/'interfaces.csv',ports)
    write_csv(out/'reach.csv',reach(ports))
    write_csv(out/'relief.csv',relief())
    cases = [core(density=d,util=u,mac_um2=m,rf_copies=c,channel=g)
             for d,u,m,c,g in product((.50,.75,1,1.25),(.55,.65,.75),(200,300,400,500),(1,2),(.12,.16,.20))]
    edges = [edge(hbm_w=w,hbm_d=d,bump_um=b,track_um=t,layers=n,link_w=l,lane_gbps=g)
             for w,d,b,t,n,l,g in product((8,9,9.5),(1.4,1.8,2.1),(40,45,55),(6,8),(2,3,4),(8,10),(16,32))]
    write_csv(out/'sweep.csv',cases)
    write_csv(out/'edge_sweep.csv',edges)
    area = Counter()
    for r in layouts[0]:
        area[r.kind] += r.area
    area['seal'] = 400-19.4**2
    area['unassigned_interior'] = 400-sum(area.values())
    result = dict(status='PROVISIONAL', signoff=False, dies=4, cores_per_die=64,
                  die_mm=[20,20], per_die_area_mm2=rounded(area),base_core=rounded(core()),
                  storage_area_mm2=64*core()['storage_mm2'],channels_mm2=area['routing']+area['NoC_PDN'],
                  base_edge=rounded(edge()), records_per_die=len(layouts[0]), banks_per_core=len(banks),
                  data_MiB_per_die=sum(r[1]*r[2] for r in SRAM[:3])/2048,
                  all_payload_MiB_per_die=sum(r['payload_KiB'] for r in storage(BASE))/16,
                  stored_bits_per_die=sum(r['stored_bits'] for r in storage(BASE))*64,
                  reference_only_mm2=56*2**23/38.1e6,
                  core_cases=len(cases), passing_core_cases=sum(c['fits_tile'] for c in cases),
                  edge_cases=len(edges), passing_edge_cases=sum(c['outline_ok'] and all(
                      c[k+'_escape_screen'] for k in ('HBM','link','host')) for c in edges),
                  max_HBM_center_L1_mm=max(p['L1_mm'] for p in ports if p['port'].startswith('H') and p['port']!='HOST'),
                  link_center_L1_mm=next(p['L1_mm'] for p in ports if p['port']=='DX'),
                  host_center_L1_mm=next(p['L1_mm'] for p in ports if p['port']=='HOST' and p['active']),
                  blockers=['N2 SRAM compiler and legal macros','mapped compute and uncore at corners',
                            '14 Gb/s PHY, clocking and interface outlines','joint bump maps, routing and channel loss',
                            'power grid, EM/IR, thermal, DFT and signoff'])
    result = rounded(result)
    (out/'results.json').write_bytes((json.dumps(result,indent=2)+'\n').encode())
    (out/'floorplan.svg').write_bytes(svg(layouts,blocks,result).encode())
    return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--expand-banks', type=Path, metavar='NEW_CSV')
    args = parser.parse_args()
    if args.expand_banks:
        if args.expand_banks.exists():
            parser.error('Choose an unused path for the bank export.')
        write_csv(args.expand_banks,expanded_banks())
    elif args.check:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            emit(out)
            for path in out.iterdir():
                if path.read_bytes()!=(ROOT/path.name).read_bytes():
                    raise SystemExit(f'Stale artifact {path.name}')
        print('M12 die artifacts reproduced')
    else:
        print(json.dumps(emit(ROOT),indent=2))
