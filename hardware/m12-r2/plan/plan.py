"""Abstract Q2 die plan in integer nanometres. No mask layers."""
from __future__ import annotations
from pathlib import Path
import argparse, csv, gzip, io, json, statistics, itertools, collections
from hashlib import sha256

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
GDS = HERE / "M12-Q2-plan.gds"
WIDTH, PITCH, TRACKS = 56, 224, 2 * (512 + 32)
HALF = 150_000
KINDS = "HBM controller link adapter host uncore DFT clock PDN routing NoC_PDN RF shared L2 tags Icache L1 panel accum tensor vector control feed margin".split()
LAYERS = {name: 100 + i for i, name in enumerate(KINDS)}
LAYERS.update(outline=90, tile=91, bank=150, router=151, lane_outline=152, feedback_outline=153, east_west=200, north_south=201,
              clock_x=210, clock_y=211, clock_via=212, labels=250)
N = 1_000_000


def rows(name):
    with (BASE / "die" / (name + ".csv")).open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def nm(a):
    return round(float(a) * N)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def box(x, y, w, h):
    return x, y, x + w, y + h


def rect(row):
    return box(*(nm(row[k]) for k in ("x", "y", "w", "h")))


def inside(a, b, tol=0):
    return min(a[0]-b[0], a[1]-b[1], b[2]-a[2], b[3]-a[3]) >= -tol


def conflict(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


# Each of the 16 x 16 outputs has four trial slots along the reduction dimension.
NX, NY = 16*4, 16
PX, PY = 500*42, 144*144
HALO = 936


def lane_extent(kind="lane"):
    # Parse the physical trial directly. Do not infer area from cell count.
    with gzip.open(BASE/"physical"/kind/"routed.def.gz","rt",encoding="ascii") as f:
        for line in f:
            if line.startswith("UNITS "):
                dbu=int(line.split()[3])
            if line.startswith("DIEAREA "):
                t=line.split()
                check(dbu==2000 and t[2:4]==["0","0"],"lane units or origin")
                w,h=map(int,t[6:8])
                check(w%2==h%2==0,"fractional nm lane size")
                return w//2,h//2
    raise ValueError("missing BF16 outline")


def slots(parent, size):
    w,h=size
    check(PX%42==0 and PY%288==0 and
          PX>=w+2*HALO and PY>=h+2*HALO,"lane clearance")
    x,y,r,t=parent
    left=((x+r-(NX-1)*PX-w)//2)//42*42
    bottom=((y+t-(NY-1)*PY-h)//2)//288*288
    bounds=box(left-HALO,bottom-HALO,(NX-1)*PX+w+2*HALO,(NY-1)*PY+h+2*HALO)
    check(inside(bounds,parent),"array outside pipe")
    return [box(left+i*PX,bottom+j*PY,w,h) for j in range(NY) for i in range(NX)]


def design():
    model = json.loads((BASE/"noc/results.json").read_bytes())["model"]
    check(model["payload_bytes"] == 64, "flit width changed")
    taps = model["endpoint_sites"]["striped"]
    tiles = {r["core"]: (nm(r["x_mm"]), nm(r["y_mm"])) for r in rows("tiles") if r["die"] == "Q2"}
    sites = {tuple(taps[k]): v for k,v in tiles.items()}
    check(len(sites) == 64, "missing tile")
    xs, ys = [sorted(set(p[i] for p in sites.values())) for i in [0,1]]
    for (i,j), p in sites.items():
        check(p == (xs[i], ys[j]), "network orientation")
    regions = {r["name"]:(r["kind"],rect(r)) for r in rows("floorplan") if r["die"] == "Q2"}
    check(len(regions)==1170, "region inventory")
    geom = collections.defaultdict(list)
    labels = []
    mark = lambda name, bounds: geom[LAYERS[name]].append(bounds)
    mark("outline", (0,0,22*N,20*N))
    for k,(kind,b) in regions.items():
        mark(kind, b)
        if "_" not in k and kind not in ("routing","NoC_PDN"):
            labels.append((k,(b[0]+b[2])//2,(b[1]+b[3])//2))
    size=lane_extent()
    fb=lane_extent("feedback")
    for core in sorted(tiles):
        for suffix in ("_M0","_M1"):
            kind,bounds=regions[core+suffix]
            check(kind=="tensor","wrong pipe")
            geom[152].extend(slots(bounds,size))
            geom[153].extend(slots(bounds,fb))
    check(len(geom[152])==len(geom[153])==131072,"BF16 outline inventory")
    offsets = [(r["kind"],rect(r)) for r in rows("banks")]
    for k,(x,y) in sorted(tiles.items()):
        labels.append((k,x,y))
        mark("tile", box(x-915000,y-790000,1830000,1580000))
        mark("router", box(x-HALF,y-HALF,2*HALF,2*HALF))
        for kind,b in offsets:
            # Q2 reflects Q0 in Y. Each bank must remain inside its type envelope.
            v = (x-915000+b[0], y+790000-b[3], x-915000+b[2], y+790000-b[1])
            check(inside(v,regions[k+"_"+kind][1],2), "bank outside "+k+"_"+kind)
            mark("bank",v)
    check(len(geom[150])==12160, "bank inventory")
    bundles=[]
    ends=collections.Counter()
    def run(src,dst,x,y,xx,yy):
        check((x==xx) != (y==yy), "not an axis-aligned link")
        h = y==yy
        lo,hi = sorted((x,xx) if h else (y,yy))
        center = y if h else x
        # Nominal 112 nm grid. Use every second track, with phase 28 nm.
        start = 28 + round((center-28-(TRACKS-1)*PITCH/2)/112)*112
        end = start+(TRACKS-1)*PITCH
        check(max(center-start,end-center)+WIDTH//2 < HALF, "pin window overflow")
        bounds = (lo,start-WIDTH//2,hi,end+WIDTH//2)
        if not h:
            bounds=bounds[1],bounds[0],bounds[3],bounds[2]
        check(inside(bounds,geom[90][0]),"off die")
        for a,b,hor,t in bundles:
            if h == hor:
                check(not conflict(bounds,t),"shared channel: "+src+" / "+a)
        bundles.append((src,dst,h,bounds))
        ends[src]+=1
        ends[dst]+=1
    names={tuple(taps[k]):k for k in tiles}
    for (i,j),(x,y) in sorted(sites.items()):
        if i<7:
            run(names[i,j],names[i+1,j],x+HALF,y,xs[i+1]-HALF,y)
        if j<7:
            run(names[i,j],names[i,j+1],x,y+HALF,x,ys[j+1]-HALF)
    for port,region in [("H0","MC0"),("H1","MC1"),("H2","MC2"),("HOST","HOST"),("DX","CX"),("DY","CY")]:
        counts=collections.Counter(tuple(v) for k,v in taps.items() if k.split(".")[0]==port)
        check(sorted(counts.values())==([8]*4 if port in ("H0","H1","H2") else [1]),"tap allocation")
        a,b,c,d=regions[region][1]
        for pos in sorted(counts):
            x,y=sites[pos]
            if port in ("H0","H1","DY"):
                check(a+HALF<=x<=c-HALF,"controller aperture")
                south=port!="DY"
                run(port,names[pos],x,d if south else b,x,y-HALF if south else y+HALF)
            else:
                check(b+HALF<=y<=d-HALF,"side aperture")
                west=port!="DX"
                run(port,names[pos],c if west else a,y,x-HALF if west else x+HALF,y)
    check(len(bundles)==127 and max(ends[k] for k in tiles)<=4, "mesh degree")
    # Recursively bisect the array. Split the longer remaining dimension in site counts.
    lengths=[]
    def clock(X,Y,depth=0):
        x,y = int(statistics.mean(X)), int(statistics.mean(Y))
        if len(X)==len(Y)==1:
            lengths.append(depth)
            return
        h=len(X)>=len(Y)
        axis=X if h else Y
        m=len(axis)//2
        mark("clock_via",box(x-240,y-240,480,480))
        for part in (axis[:m],axis[m:]):
            middle=int(statistics.mean(part))
            z=x if h else y
            lo,hi=sorted((middle,z))
            mark("clock_x" if h else "clock_y",(lo-240,y-240,hi+240,y+240) if h
                 else (x-240,lo-240,x+240,hi+240))
            clock(part if h else X,Y if h else part,depth+hi-lo)
    clock(xs,ys)
    check(len(set(lengths))==1 and len(lengths)==64, "clock length mismatch")
    return geom,bundles,labels,lengths


def products():
    geom,links,labels,clock=design()
    out=io.StringIO()
    w=csv.writer(out,lineterminator="\n")
    w.writerow(["source","other_end","axis","left_nm","bottom_nm","right_nm","top_nm","tracks_both_ways"])
    totals=[]
    for src,dst,h,(a,b,c,d) in links:
        w.writerow([src,dst,"X" if h else "Y",a,b,c,d,TRACKS])
        totals.append((c-a) if h else (d-b))
    result=dict(units="nm",layers=LAYERS,rectangles={k:len(v) for k,v in geom.items()},
         lane_test={"outline_nm":lane_extent(),"alternative_nm":lane_extent("feedback"),
                    "pitch_nm":[PX,PY],"shape":[NX,NY],
                    "clearance_per_side_nm":HALO,"outline_count":len(geom[152]),
                    "silicon_qualified":False},
         signal_bits_per_direction=512,control_budget_per_direction=32,links=len(links),
         horizontal=sum(h for _,_,h,_ in links),tracks=TRACKS*len(links),
         track_pitch=PITCH,width=WIDTH,aperture=2*HALF,occupied=(TRACKS-1)*PITCH+WIDTH,
         centerline_sum_mm=round(sum(totals)*TRACKS/N,6),longest_track_mm=max(totals)/N,
         clock_paths=len(clock),clock_length_mm=clock[0]/N,clock_branches=len(geom[210])+len(geom[211]),
         gds_sha256=sha256(GDS.read_bytes()).hexdigest())
    return {"links.csv":out.getvalue(),"results.json":json.dumps(result,indent=2)+"\n"}


def stream(generate):
    import klayout.db as db
    geom,links,labels,clock=design()
    if generate:
        l=db.Layout()
        l.dbu=.001
        top=l.create_cell("M12_Q2_PLAN_ONLY")
        for num,trial in ((152,"lane"),(153,"feedback")):
            tile=l.create_cell("BF16_"+trial.upper()+"_EXTENT_ONLY")
            w,h=lane_extent(trial)
            tile.shapes(l.layer(num,0)).insert(db.Box(0,0,w,h))
            for left,bottom,_,_ in geom[num][::NX*NY]:
                top.insert(db.CellInstArray(tile.cell_index(),db.Trans(left,bottom),
                           db.Vector(PX,0),db.Vector(0,PY),NX,NY))
        for layer,rects in geom.items():
            if layer in (152,153):
                continue
            dest=top.shapes(l.layer(layer,0))
            for r in rects:
                dest.insert(db.Box(*r))
        for k,x,y in labels:
            text=db.Text(k,db.Trans(x,y))
            text.size=96_000
            top.shapes(l.layer(250,0)).insert(text)
        arrays={}
        for src,dst,h,(a,b,c,d) in links:
            key=(h,c-a if h else d-b)
            if key not in arrays:
                cell=l.create_cell(("X" if h else "Y")+str(key[1]))
                layer=l.layer(200 if h else 201,0)
                for i in range(TRACKS):
                    t=i*PITCH
                    r=(0,t,c-a,t+WIDTH) if h else (t,0,t+WIDTH,d-b)
                    cell.shapes(layer).insert(db.Box(*r))
                arrays[key]=cell.cell_index()
            top.insert(db.CellInstArray(arrays[key],db.Trans(a,b)))
        opt=db.SaveLayoutOptions()
        opt.gds2_write_timestamps=False
        l.write(str(GDS),opt)
    # Re-open binary geometry. Match every individual box, including all hierarchy transforms.
    l=db.Layout()
    l.read(str(GDS))
    top=l.top_cell()
    check(abs(l.dbu-.001)<1e-12 and top.name=="M12_Q2_PLAN_ONLY","stream header")
    for src,dst,h,(a,b,c,d) in links:
        for i in range(TRACKS):
            t=i*PITCH
            geom[200 if h else 201].append((a,b+t,c,b+t+WIDTH) if h else (a+t,b,a+t+WIDTH,d))
    for num,expected in geom.items():
        it=top.begin_shapes_rec(l.layer(num,0))
        got=[]
        while not it.at_end():
            check(it.shape().is_box(),"non-box")
            z=it.shape().box.transformed(it.trans())
            got.append((z.left,z.bottom,z.right,z.top))
            it.next()
        check(sorted(expected)==sorted(got),"GDS mismatch layer "+str(num))
    print("GDS readback passed",sum(map(len,geom.values())),"boxes")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--build",action="store_true")
    p.add_argument("--read-gds",action="store_true")
    opt=p.parse_args()
    if opt.build or opt.read_gds:
        stream(opt.build)
    for name,value in products().items():
        if opt.build:
            (HERE/name).write_bytes(value.encode())
        else:
            check((HERE/name).read_bytes()==value.encode(),name)
    print("Q2 connectivity plan checked.")

