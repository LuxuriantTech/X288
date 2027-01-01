"""M12 revision 2 geometry and resource screens. No vendor design rules or technology files."""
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
            spare=.02, check=8, pack=.85, rf_copies=1, channel=.16, acc_um2=3., feed_mm2=.04)
EDGE = dict(hbm_w=9., hbm_d=1.8, link_w=10., link_d=1.6, seal=.3,
            corner=.4, gap=.6, bump_um=45, signal_fraction=.5,
            track_um=6, layers=3, track_fill=.65, lane_gbps=32, goodput=.90)
W,H=22.,20.
REVISION = dict(revision='M12-R2', source='X288-M12',die_mm=[22,20],die_gap_mm=2,
                interposer_mm=[74,70], package_mm=[100,100], stack_mm=[12,12],
                host_die='Q2', masks=['A','B','B','A'], rotation_deg=[0,0,180,180],
                dies=4,clusters_per_die=8,cores_per_cluster=8,aggregate_cores=256,
                accum_bytes_per_core=4096, bank_count_per_core=190, stack_count=12,
                HBM_channels=384, HBM_DQ_per_die=6144, aggregate_BF16_MAC_slots=524288)


def package(width=22,interposer=74,gap=2,side_gap=1,stack_w=12):
    rows = [('SUB','substrate',0,0,100,100,-1),('INT','interposer',0,0,interposer,70,-1)]
    for q in range(4):
        sx,sy = (-1 if q%2==0 else 1),(1 if q<2 else -1)
        rows.append((f'Q{q}','logic',sx*(width+gap)/2,sy*11,width,20,q))
        for i,(x,y) in enumerate(((6.5,28),(19.5,28),(width+gap/2+side_gap+stack_w/2,8))):
            rows.append((f'H{3*q+i:02d}','memory',sx*x,sy*y,stack_w,12,q))
    return [dict(ref=r,kind=k,x=x,y=y,width=w,depth=h,quadrant=q,
                 mask='ABBA'[q] if k=='logic' else '',rotation_deg=180*(q//2) if k=='logic' else '',
                 x_min=x-w/2,y_min=y-h/2,x_max=x+w/2,y_max=y+h/2) for r,k,x,y,w,h,q in rows]


ZONES={r['ref']:(r['x'],r['y'],r['width'],r['depth']) for r in package()}
ZONES['HOST']=(0,-105,70,16)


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


def core(width=W,**mods):
    p=BASE | mods
    storage_area=sum(r['footprint_mm2'] for r in storage(p))
    tw=(width-5.6-.8-6*p['channel'])/8
    th=(H-5.6-.8-6*p['channel'])/8
    acc=32768*p['acc_um2']/1e6
    other=128*p['vector_um2']/1e6+p['other_mm2']+acc+p['feed_mm2']
    cells=2048*p['mac_um2']/1e6+other
    available=tw*th-storage_area
    limit=available*p['util']
    return dict(**p,die_width_mm=width,tile_w_mm=tw,tile_h_mm=th,tile_mm2=tw*th,
                storage_mm2=storage_area,acc_cell_mm2=acc,cell_demand_mm2=cells,
                cell_ceiling_mm2=limit,mac_ceiling_um2=(limit-other)*1e6/2048,
                max_acc_um2=(limit-cells+acc)*1e6/32768,
                min_util=cells/available if available>0 else None,
                residual_mm2=available-cells/p['util'],fits_tile=cells<=limit)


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
        return replace(self, x=W-self.x-self.w if q in (1,3) else self.x,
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


def perimeter(p,recenter=False):
    s,h,d=p['seal'],p['hbm_w'],p['hbm_d']
    w,t=p['link_w'],p['link_d']
    delta=(p['gap']+h)/2 if recenter else 5.5
    side_center=7.15 if recenter else 7.
    out=[]
    for i,c in enumerate((11+delta,11-delta)):
        out.extend([Rect(f'H{i}','HBM',c-h/2,20-s-d,h,d),
                    Rect(f'MC{i}','controller',c-h/2,20-s-d-.6,h,.6)])
    return out+[
        Rect('H2','HBM',s,side_center-h/2,d,h),Rect('MC2','controller',s+d,side_center-h/2,.6,h),
        Rect('HOST','host',s,12,2.4,4.5),
        Rect('DX','link',22-s-t,10-w/2,t,w),Rect('DY','link',11-w/2,s,w,t),
        Rect('CX','adapter',22-s-t-.6,10-w/2,.6,w),Rect('CY','adapter',11-w/2,s+t,w,.6),
        Rect('BOOT','uncore',.3,.3,2.4,2.),Rect('DMA','uncore',2.9,.3,1.9,2.2),
        Rect('PTW','uncore',17.2,.3,2.1,2.2),Rect('PLL','clock',19.5,2.7,2.2,2.1),
        Rect('CMD','uncore',19.5,15.2,2.2,1.9),Rect('DFT','DFT',19.5,.3,2.2,2.2),
        Rect('PG0','PDN',5,.3,.8,2.2),Rect('PG1','PDN',16.2,.3,.8,2.2)]


def axis(i,t):
    return i*t+(i-int(i>=4))*.16+(.8 if i>=4 else 0)


def center_blocks():
    tw,th=core()['tile_w_mm'],core()['tile_h_mm']
    out=[]
    for i in range(7):
        x,y=axis(i,tw)+tw,axis(i,th)+th
        g=.8 if i==3 else .16
        kind='NoC_PDN' if i==3 else 'routing'
        out.append(Rect(f'V{i}',kind,2.9+x,2.7,g,14.4))
        for j in range(8):
            out.append(Rect(f'R{i}_{j}',kind,2.9+axis(j,tw),2.7+y,tw,g))
    return out



def tile():
    p = core()
    tw, side, area = p['tile_w_mm'],p['tile_h_mm'],p['storage_mm2']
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
    y=0
    def add(name,kind,cell,split=1):
        nonlocal y
        h=cell/BASE['util']/(tw-width)
        w=(tw-width)/split
        for i in range(split):
            blocks.append(Rect(name+str(i) if split>1 else name,kind,width+i*w,y,w,h))
        y+=h
    for pipe in range(2):
        add(f'M{pipe}','tensor',1024*BASE['mac_um2']/1e6)
        add(f'A{pipe}','accum',16384*BASE['acc_um2']/1e6,2)
    add('VEC','vector',128*BASE['vector_um2']/1e6)
    add('CTL','control',BASE['other_mm2'])
    add('FEED','feed',BASE['feed_mm2'])
    blocks.append(Rect('FREE','margin',width,y,tw-width,side-y))
    check(blocks,Rect('tile','frame',0,0,tw,side))
    return blocks,banks


def design(q):
    blocks,_=tile()
    tw,th=core()['tile_w_mm'],core()['tile_h_mm']
    full=perimeter(EDGE)+center_blocks()
    for i in range(64):
        for r in blocks:
            full.append(replace(r,name=f'C{i:02d}_{r.name}',
                                x=r.x+2.9+axis(i%8,tw),y=r.y+2.7+axis(i//8,th)))
    full=[r.orient(q) for r in full]
    check(full,Rect('seal interior','frame',.3,.3,21.4,19.4))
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


def edge(recenter=False,**mods):
    p=EDGE | mods
    half=11-p['corner']-p['seal']
    allowance=half-p['gap']/2
    delta=(p['gap']+p['hbm_w'])/2 if recenter else 5.5
    actual_gap=2*delta-p['hbm_w']
    end_margin=half-delta-p['hbm_w']/2
    try:
        check(perimeter(p,recenter)+[Rect('array','array',2.9,2.7,16.4,14.4)],
              Rect('seal interior','frame',p['seal'],p['seal'],22-2*p['seal'],20-2*p['seal']))
        conflict=''
    except ValueError as exc:
        conflict=str(exc)
    if not conflict and (end_margin < -1e-8 or actual_gap<p['gap']-1e-8):
        conflict='corner or separation'
    return dict(**p,recenter=recenter,hbm_limit_mm=allowance,fixed_width_limit_mm=min(2*(half-5.5),11-p['gap']),
                actual_gap_mm=actual_gap,corner_extra_each_mm=end_margin,
                side_limit_mm=9.7 if recenter else 9.4,
                movable_edge_slack_mm=2*(allowance-p['hbm_w']),
                outline_ok=not conflict,conflict=conflict,
                **{k+'_'+key:v for k in ('HBM','link','host') for key,v in route(k,p).items()})


def interfaces(q, full):
    x,y,_,_ = ZONES[f'Q{q}']
    for r in full:
        if r.kind not in ('HBM','link','host'):
            continue
        a,b = r.center
        gx,gy = a+x-11,b+y-10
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
    tw,th=core()['tile_w_mm'],core()['tile_h_mm']
    for q in range(4):
        dx,dy,_,_ = ZONES[f'Q{q}']
        for i in range(64):
            for bank in banks:
                r = replace(bank, x=bank.x+2.9+axis(i%8,tw),
                            y=bank.y+2.7+axis(i//8,th)).orient(q)
                yield dict(die=f'Q{q}',core=f'C{i:02d}',**asdict(r),
                           package_x_mm=dx-11+r.x, package_y_mm=dy-10+r.y)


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



def geometry(width=22,interposer=74,gap=2,side_gap=1,stack_w=12):
    rows=package(width,interposer,gap,side_gap,stack_w)
    def frame(r):
        return Rect(r['ref'],r['kind'],r['x_min'],r['y_min'],r['width'],r['depth'])
    placed=list(map(frame,rows[2:]))
    error=''
    try:
        check([frame(rows[1])],frame(rows[0]))
        check(placed,frame(rows[1]))
    except ValueError as exc:
        error=str(exc)
    edge_x=interposer/2-max(max(abs(r.x),abs(r.x+r.w)) for r in placed)
    edge_y=35-max(r.y+r.h for r in placed)
    # Axis-aligned spacing screen. A pair with positive gaps on both axes
    # passes when at least one of those gaps meets the rectangular rule.
    pair_clearance=min(max(a.x-b.x-b.w,b.x-a.x-a.w,a.y-b.y-b.h,b.y-a.y-a.h)
                       for i,a in enumerate(placed) for b in placed[:i])
    return dict(die_width_mm=width,interposer_width_mm=interposer,die_gap_x_mm=gap,
                side_gap_mm=side_gap,stack_width_mm=stack_w,rim_x_mm=edge_x,rim_y_mm=edge_y,
                minimum_axis_clearance_mm=pair_clearance,error=error,contained_no_overlap=not error,
                reference_clearances=not error and min(edge_x,edge_y,pair_clearance)>=1 and gap>=2,
                edge_pair_spare_mm=width-20,retiled_margin_mm2=core(width)['residual_mm2'])


def records(layouts):
    for q,full in enumerate(layouts):
        x,y,w,h=ZONES[f'Q{q}']
        for r in full:
            a,b=r.center
            yield dict(die=f'Q{q}',mask='ABBA'[q],rotation_deg=180*(q//2),
                       **asdict(r),area_mm2=r.area,package_x_mm=r.x+x-w/2,package_y_mm=r.y+y-h/2,
                       center_x_mm=a,center_y_mm=b,package_center_x_mm=a+x-w/2,package_center_y_mm=b+y-h/2)


def tiles():
    for q in range(4):
        dx,dy,_,_=ZONES[f'Q{q}']
        for i in range(64):
            r=Rect(f'C{i:02d}','tile',2.9+axis(i%8,1.83),2.7+axis(i//8,1.58),1.83,1.58).orient(q)
            a,b=r.center
            yield dict(die=f'Q{q}',core=r.name,cluster=i//8,column=i%8,
                       x_mm=a,y_mm=b,package_x_mm=dx-11+a,package_y_mm=dy-10+b,w_mm=r.w,h_mm=r.h)


def emit(out):
    from drawing import svg
    if not geometry()['reference_clearances']:
        raise ValueError('primary package failed')
    layouts=[design(q) for q in range(4)]
    blocks,banks=tile()
    ports=[p for q,full in enumerate(layouts) for p in interfaces(q,full)]
    write_csv(out/'package.csv',package())
    write_csv(out/'floorplan.csv',records(layouts))
    write_csv(out/'tiles.csv',tiles())
    write_csv(out/'interfaces.csv',ports)
    write_csv(out/'banks.csv',(asdict(r) for r in banks))
    write_csv(out/'sram.csv',storage(BASE))
    write_csv(out/'reach.csv',reach(ports))
    alt=[geometry(*args) for args in [(22,74),(22,70),(21,70),(20,70),(21,70,1,.5),
                                       (22,70,1,.5),(22,70,2,1,10),(21,72)]]
    write_csv(out/'alternatives.csv',alt)
    cases=[core(density=d,util=u,mac_um2=m,rf_copies=c,channel=g,acc_um2=a)
           for d,u,m,c,g,a in product((.75,1,1.25),(.55,.65,.75),(300,400,450),(1,2),(.16,.20),(2,3,5))]
    edges=[edge(recenter=r,hbm_w=w,hbm_d=d,bump_um=b,track_um=t,layers=n)
           for r,w,d,b,t,n in product((False,True),(9,9.4,9.6,9.7,10,10.1),(1.8,2.1),(45,60),(6,8),(2,3,4))]
    write_csv(out/'sweep.csv',cases)
    write_csv(out/'edge_sweep.csv',edges)
    area=Counter()
    for r in layouts[0]:
        area[r.kind]+=r.area
    area['seal']=440-21.4*19.4
    area['unassigned_interior']=440-sum(area.values())
    result=dict(status='PROVISIONAL',signoff=False,revision='M12-R2',dies=4,cores_per_die=64,
                die_mm=[22,20],per_die_area_mm2=rounded(area),base_core=rounded(core()),
                storage_area_mm2=64*core()['storage_mm2'],channels_mm2=area['routing']+area['NoC_PDN'],
                base_edge=rounded(edge()),base_package=rounded(geometry()),records_per_die=len(layouts[0]),
                banks_per_core=len(banks),primary_data_MiB_per_die=56,all_payload_MiB_per_die=63,
                extra_accum_KiB_per_die=256,stored_SRAM_bits_per_die=sum(r['stored_bits'] for r in storage(BASE))*64,
                physical_ports=len(ports),active_ports=sum(p['active'] for p in ports),
                core_cases=len(cases),passing_core_cases=sum(c['fits_tile'] for c in cases),
                edge_cases=len(edges),passing_edge_cases=sum(c['outline_ok'] and all(
                    c[k+'_escape_screen'] for k in ('HBM','link','host')) for c in edges),
                max_HBM_center_L1_mm=max(p['L1_mm'] for p in ports if p['port'] in ('H0','H1','H2')),
                link_center_L1_mm=next(p['L1_mm'] for p in ports if p['port']=='DX'),
                host_center_L1_mm=next(p['L1_mm'] for p in ports if p['port']=='HOST' and p['active']),
                blockers=['compiled SRAM dimensions','accumulation feedback, routing and timing',
                          'IP outlines and qualified bump maps','package and 14 Gb/s channel closure',
                          'power, cooling, test, physical verification and yield'])
    result=rounded(result)
    for name,obj in [('revision',REVISION),('results',result)]:
        (out/(name+'.json')).write_bytes((json.dumps(obj,indent=2)+'\n').encode())
    (out/'floorplan.svg').write_bytes(svg(layouts,blocks,package(),result).encode())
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
