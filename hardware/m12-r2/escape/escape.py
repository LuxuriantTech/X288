"""M12 R2 interposer experiment. Coordinates are micrometres, +Y north."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
from itertools import combinations
import io
import json
from math import hypot
from pathlib import Path

HERE=Path(__file__).resolve().parent
PITCH=45
COLS,ROWS=200,40
ACTIVE=160
PAD=24
VIA=10
WIDTH,GAP=3,3
OFFSETS=(12,19)
LAYERS=4
BOUND=(37000,35000)


def check(test,msg):
    if not test:
        raise ValueError(msg)


@dataclass(frozen=True)
class Port:
    q:int
    index:int
    # Unit vectors of the local basis, first across the edge, then towards memory.
    across:tuple
    outward:tuple
    logic:tuple
    stack:tuple
    remap:int=18

    @property
    def name(self):
        return f"H{self.q*3+self.index:02d}"

    def xy(self,u,v):
        x,y=self.logic
        return (x+u*self.across[0]+v*self.outward[0], y+u*self.across[1]+v*self.outward[1])

    @property
    def shift_columns(self):
        return self.remap if self.index==1 else 0

    def site(self,side,c,r):
        # Rows increase away from the inter-field gap at both ends.
        u=(c-(COLS-1)/2-(self.shift_columns if side else 0))*PITCH
        v=((ROWS-1)/2-r)*PITCH
        return self.xy(u,8200-v if side else v)

    def field(self,side):
        return self.xy(-self.shift_columns*PITCH if side else 0,8200 if side else 0)

    def rectangle(self,side):
        # The complete landing window, including a half pitch at the rim.
        u=-self.shift_columns*PITCH if side else 0
        v=8200*side
        return box(self.xy(u-4500,v-900),self.xy(u+4500,v+900))


def ports(remap=18):
    for q in range(4):
        sx=-1 if q&1 else 1
        sy=-1 if q&2 else 1
        for i,(x,y,a,b) in enumerate(((-6500,19800,-6500,28000),
                                       (-17500,19800,-19500,28000),
                                       (-21800,8000,-30000,8000))):
            across,outward=((sx,0),(0,sy)) if i<2 else ((0,sy),(-sx,0))
            yield Port(q,i,across,outward,(sx*x,sy*y),(sx*a,sy*b),remap)


def box(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])


def union(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])


def distance(a,b):
    return hypot(max(0,a[0]-b[2],b[0]-a[2]),max(0,a[1]-b[3],b[1]-a[3]))


def within(inner,outer):
    return min(inner[0]-outer[0],inner[1]-outer[1],outer[2]-inner[2],outer[3]-inner[3])


def paired_rank(j):
    # Reverse the order of pairs, keeping the longer dogbone behind the shorter one.
    return 14-2*(j//2)+j%2


def signal(col,j):
    channel,sub=divmod(col,5)
    kind="DQ" if sub<4 else "AUX"
    return channel,kind,(sub%4)*16+j


def landing(p,side,c,r):
    col=c-20-side*p.shift_columns
    if r%2:
        return "RETURN" if r%4==1 else "POWER"
    if not 0<=col<ACTIVE:
        return "EXCLUDED"
    if not 4<=r<=34:
        return "SPARE"
    j=(r-4)//2
    return signal(col,paired_rank(j) if side else j)


@dataclass(frozen=True)
class Route:
    col:int
    rank:int
    layer:int
    source:tuple
    dest:tuple
    net:tuple
    points:tuple

    def segments(self):
        return tuple(box(a,b) for a,b in zip(self.points,self.points[1:]))

    @property
    def length(self):
        return sum(hypot(a[0]-b[0],a[1]-b[1]) for a,b in zip(self.points,self.points[1:]))


def route(p,col,j,offsets=OFFSETS):
    src=(20+col,4+2*j)
    dst=(src[0]+p.shift_columns,4+2*paired_rank(j))
    a=p.site(0,*src)
    b=p.site(1,*dst)
    delta=offsets[j%2]*(1 if j%4>=2 else -1)
    def shift(pt):
        return tuple(pt[k]+p.across[k]*delta for k in (0,1))
    return Route(col,j,1+j//4,src,dst,signal(col,j),(a,shift(a),shift(b),b))


def channel_clearance(group):
    # Segment bounding boxes are exact for rectilinear segments, including bends.
    segs=[r.segments() for r in group]
    return min(distance(x,y) for a,b in combinations(segs,2) for x in a for y in b)


def site_count(p,side):
    count=Counter()
    pins=set()
    for c in range(COLS):
        for r in range(ROWS):
            t=landing(p,side,c,r)
            if isinstance(t,tuple):
                check(t not in pins,"Duplicate terminal")
                pins.add(t)
                count[t[1]]+=1
            else:
                count[t]+=1
    return count,pins


def audit_port(p):
    left,tx=site_count(p,0)
    right,rx=site_count(p,1)
    check(left==right and tx==rx,"Endpoint map differs")
    expected={(c,kind,k) for c in range(32) for kind,n in (("DQ",64),("AUX",16)) for k in range(n)}
    check(tx==expected,"Incomplete channel map")
    sx,sy=p.stack
    stack_margin=within(p.rectangle(1),(sx-6000,sy-6000,sx+6000,sy+6000))
    check(stack_margin>=0,"Landing outside memory envelope")
    field=union(p.rectangle(0),p.rectangle(1))
    ax=p.across
    active=set()
    layer_counts=Counter()
    lengths=Counter()
    local_min=float("inf")
    via_min=float("inf")
    max_offset=0
    pair_tests=0
    for col in range(ACTIVE):
        layers={i:[] for i in range(1,LAYERS+1)}
        for j in range(16):
            path=route(p,col,j)
            a,b,c,d=path.points
            check(landing(p,0,*path.source)==path.net==landing(p,1,*path.dest),"Endpoint pairing")
            check(path.net not in active,"Reused net")
            active.add(path.net)
            check(a==p.site(0,*path.source) and d==p.site(1,*path.dest),"Detached escape")
            check(all((x==u) != (y==v) for (x,y),(u,v) in zip(path.points,path.points[1:])),
                  "Nonrectilinear segment")
            check(all(within(s,field)>=WIDTH/2 for s in path.segments()),"Outside corridor")
            check(sum((c[k]-b[k])*ax[k] for k in (0,1))==0,"Trunk changes column")
            check(sum((d[k]-a[k])*ax[k] for k in (0,1))==0,"Misaligned endpoints")
            delta=abs(sum((b[k]-a[k])*ax[k] for k in (0,1)))
            check(0<delta<PITCH/2,"Dogbone crossed column boundary")
            max_offset=max(max_offset,delta)
            # Other sites on the same axis are at least one row away from a stub.
            # A trunk is delta from its own column axis and >= pitch-delta from neighbours.
            via_min=min(via_min,delta,PITCH-delta)
            layers[path.layer].append(path)
            lengths[path.length]+=1
            layer_counts[path.layer]+=1
        for group in layers.values():
            check(len(group)==4,"Track group size")
            local_min=min(local_min,channel_clearance(group))
            pair_tests+=len(group)*(len(group)-1)//2
    check(active==expected,"Route coverage")
    adjacent_min=PITCH-2*max_offset
    copper_gap=min(local_min,adjacent_min)-WIDTH
    via_gap=via_min-(VIA+WIDTH)/2
    check(min(copper_gap,via_gap,PITCH-PAD,PITCH-VIA)>=GAP,"Insufficient clearance")
    return dict(stack=p.name,die=f"Q{p.q}",port=f"H{p.index}",logic_um=p.logic,
                stack_um=p.stack,memory_field_um=p.field(1),memory_rim_um=stack_margin,
                memory_shift_columns=p.shift_columns,sites_per_end=dict(left),nets=len(active),
                tracks_per_layer=dict(layer_counts),local_net_pairs_checked=pair_tests,
                intra_column_min_center_um=local_min,adjacent_column_center_bound_um=adjacent_min,
                min_trace_edge_gap_um=copper_gap,min_trace_via_edge_bound_um=via_gap,
                min_pad_edge_gap_um=PITCH-PAD,planar_lengths_um=dict(lengths),
                min_length_um=min(lengths),max_length_um=max(lengths),
                skew_span_um=max(lengths)-min(lengths),corridor_box_um=field,
                logic_window_um=p.rectangle(0),stack_window_um=p.rectangle(1),
                example_DQ0_channel0_um=route(p,0,0).points)

def check_interfaces(ps):
    def read(name):
        with (HERE.parent/"die"/name).open(encoding="utf-8-sig",newline="") as f:
            return list(csv.DictReader(f))
    def um(r,*keys):
        return tuple(round(float(r[k])*1000,6) for k in keys)
    rows=read("interfaces.csv")
    interfaces={r["destination"]:r for r in rows if r["port"] in ("H0","H1","H2")}
    check(len(interfaces)==len(ps),"Interface count")
    check([r["die"] for r in rows if r["port"]=="HOST" and r["active"]=="True"]==["Q2"],"Host owner")
    regions=read("floorplan.csv")
    phys={(r["die"],r["name"]):r for r in regions if r["kind"]=="HBM"}
    package={r["ref"]:um(r,"x_min","y_min","x_max","y_max") for r in read("package.csv")}
    check(package["INT"]==(-37000,-35000,37000,35000),"Interposer outline")
    check(package["SUB"]==(-50000,-50000,50000,50000),"Substrate outline")
    die_rim=1e9
    for p in ps:
        r=interfaces[p.name]
        q=f"Q{p.q}"
        check(r["active"]=="True" and (r["die"],r["port"])==(q,f"H{p.index}"),"Die owner")
        check(um(r,"x_mm","y_mm")==p.logic and um(r,"target_x_mm","target_y_mm")==p.stack,"Port geometry")
        check(int(r["wires"])==2560 and int(r["bump_sites"])==8000,"Pin allocation")
        v=phys[q,r["port"]]
        a,b,w,h=um(v,"package_x_mm","package_y_mm","w","h")
        check((a,b,a+w,b+h)==p.rectangle(0),"Landing does not fit PHY")
        sx,sy=p.stack
        check(package[p.name]==(sx-6000,sy-6000,sx+6000,sy+6000),"Stack dimensions")
        die_rim=min(die_rim,within(p.rectangle(0),package[q]))
        check(within(package[p.name],package["INT"])>=0,"Stack outside interposer")
    check(die_rim>=300,"PHY seal exclusion")
    return dict(matched_phys=len(ps),matched_stacks=len(ps),min_logic_field_rim_um=die_rim,host_owner="Q2")


def stress():
    # Fixed 45 um columns with max excursion 19 um. One-sided offsets must
    # satisfy trace-via spacing and trace pitch. Repacking is a count only.
    out=[]
    for layers,width,gap,via in ((4,3,3,10),(3,3,3,10),(5,3,3,10),(4,4,3,10),
                                 (4,3,4,10),(4,3,5,10),(4,3,3,16),(4,3,3,20)):
        keep=via/2+width/2+gap
        one_side=max(0,1+int((19-keep)//(width+gap)))
        count=ACTIVE*2*one_side*layers
        slack=min(7-width-gap,12-via/2-width/2-gap)
        out.append(dict(layers=layers,width_um=width,clear_um=gap,via_um=via,
                        repack_upper_bound=count,deficit_per_stack=max(0,2560-count),
                        fixed_offsets_spacing_margin_um=slack,
                        fixed_assignment_fits=layers>=4 and slack>=0))
    return out


def evaluate():
    ps=list(ports())
    matched=check_interfaces(ps)
    records=[audit_port(p) for p in ps]
    original=[audit_port(p) for p in ports(remap=15)]
    old_gaps=[distance(a["corridor_box_um"],b["corridor_box_um"]) for a,b in combinations(original,2)]
    check(min(old_gaps)>=GAP,"Original corridor collision")
    check(min(r["memory_rim_um"] for r in records)>=300,"Revised stack field margin")
    gaps=[distance(a["corridor_box_um"],b["corridor_box_um"]) for a,b in combinations(records,2)]
    check(min(gaps)>=GAP,"Cross-stack corridor collision")
    rim=min(within(r["corridor_box_um"],(-BOUND[0],-BOUND[1],*BOUND)) for r in records)
    check(rim>=0,"Outside interposer")
    counts=Counter()
    for r in records:
        counts.update(r["sites_per_end"])
    lengths=Counter()
    for r in records:
        lengths.update(r["planar_lengths_um"])
    total=sum(r["nets"] for r in records)
    check(total==30720 and sum(counts.values())==96000,"Module total")
    return dict(disposition="Interposer geometry experiment only. No production pinout or electrical qualification.",
        inputs=matched, selected_H1_shift_columns=18, per_stack=records,
        previous_H1=dict(shift_columns=15,full_module_routes=sum(r["nets"] for r in original),
                         minimum_corridor_gap_um=min(old_gaps),
                         H1_stacks=[r for r in original if r["port"]=="H1"]),
        module=dict(nets=total,sites_both_ends=2*sum(counts.values()),one_end_site_classes=dict(counts),
                    planar_segments=3*total,planar_lengths_um=dict(lengths),
                    planar_sum_mm=sum(k*n for k,n in lengths.items())/1000,
                    local_pairs_checked=sum(r["local_net_pairs_checked"] for r in records),
                    inter_corridor_checks=len(gaps),minimum_corridor_gap_um=min(gaps),
                    minimum_corridor_to_interposer_edge_um=rim,signal_layers=LAYERS,
                    routed_tracks_per_layer=sum(r["tracks_per_layer"][1] for r in records)),
        sensitivity=stress(),column_shifts_H1=[
            dict(forward_columns=k,stack_field_rim_um=1500-abs(2000-k*PITCH),
                 outer_unused_columns=20-k,
                 fits_300um_trial=(1500-abs(2000-k*PITCH)>=300 and k<=20))
            for k in (0,12,15,18,20,21)])


def table(header,rows):
    buf=io.StringIO()
    w=csv.writer(buf,lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


def expand(directory):
    directory.mkdir(parents=True,exist_ok=True)
    with (directory/"routes.csv").open("x",encoding="ascii",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(["stack","channel","class","lane","layer","logic_col","logic_row",
                    "stack_col","stack_row",*[f"{a}{i}_um" for i in range(4) for a in ("x","y")],"length_um"])
        for p in ports():
            for col in range(ACTIVE):
                for j in range(16):
                    r=route(p,col,j)
                    w.writerow([p.name,*r.net,r.layer,*r.source,*r.dest,
                                *(v for xy in r.points for v in xy),r.length])
    with (directory/"sites.csv").open("x",encoding="ascii",newline="") as f:
        w=csv.writer(f,lineterminator="\n")
        w.writerow(["stack","side","col","row","x_um","y_um","channel","class","lane"])
        for p in ports():
            for side in (0,1):
                for c in range(COLS):
                    for row in range(ROWS):
                        net=landing(p,side,c,row)
                        if isinstance(net,str):
                            net=("",net,"")
                        w.writerow([p.name,("logic","memory")[side],c,row,*p.site(side,c,row),*net])

def diagram(data):
    lines=['<svg xmlns="http://www.w3.org/2000/svg" width="1260" height="850" viewBox="0 0 1260 850">',
           '<title>M12 R2 HBM landing and track assignment</title>',
           '<desc>All twelve landing corridors and a four-track escape detail for one channel at Q0.</desc>',
           '<rect width="1260" height="850" fill="white"/>',
           '<g fill="#151515" font-family="Arial, Helvetica, sans-serif">']
    put=lines.append
    def text(x,y,label,size=16,bold=400,anchor="start"):
        put(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{bold}">{label}</text>')
    def line(x1,y1,x2,y2,stroke="#333",w=1):
        put(f'<path d="M{x1:g} {y1:g}L{x2:g} {y2:g}" stroke="{stroke}" stroke-width="{w}"/>')
    def rect(b,fill,stroke="#222",sw=1):
        a,b,c,d=b
        put(f'<rect x="{a:g}" y="{b:g}" width="{c-a:g}" height="{d-b:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
    text(40,40,"X288  /  M12 R2",15,700)
    text(630,40,"INTERPOSER STUDY",15,700,"middle")
    text(1220,40,"01  /  HBM",15,700,"end")
    line(40,55,1220,55)
    text(40,102,"Twelve independent memory corridors",34,700)
    text(40,134,"74 × 70 mm interposer     /     30,720 signals     /     4 signal layers     /     18-column shift on H1",18)
    line(638,165,638,753,"#bbb")
    text(40,184,"01    PLAN VIEW",16,700)
    text(598,184,"North up",15,400,"end")
    def xy(x,y):
        return 320+.0075*x,477-.0075*y
    def plan(b,fill="none",stroke="#333",sw=1):
        a,b,c,d=b
        rect((*xy(a,d),*xy(c,b)),fill,stroke,sw)
    plan((-37000,-35000,37000,35000),"#fafafa","#111",1.7)
    for q in range(4):
        x=12000*(1 if q&1 else -1)
        y=11000*(-1 if q&2 else 1)
        plan((x-11000,y-10000,x+11000,y+10000),"#e6e6e6")
        a,b=xy(x,y)
        text(a,b+5,f"Q{q}",20,700,"middle")
        if q==2:
            text(a,b+25,"Host",13,400,"middle")
    for p,r in zip(ports(),data["per_stack"]):
        x,y=p.stack
        plan((x-6000,y-6000,x+6000,y+6000),"#fff","#333")
        a,b=xy(x+(3200 if x>0 else -3200) if p.index==2 else x,
               y if p.index==2 else y+(3500 if y>0 else -3500))
        text(a,b+5,p.name,14,700,"middle")
        # Sixteen representative trunks, plus full landing windows.
        for col in range(0,160,10):
            route_pts=route(p,col,0).points
            line(*xy(*route_pts[1]),*xy(*route_pts[2]),"#555",1)
        for k in ("logic_window_um","stack_window_um"):
            plan(r[k],"#151515","#111",.6)
    text(674,184,"02    ONE CHANNEL AT THE LOGIC EDGE",16,700)
    text(674,218,"H00   /   layer 1   /   5 columns",21,700)
    text(674,247,"Four DQ columns and one trial auxiliary column",16)
    # Physical scale within the selected logic field. Trunks continue upwards.
    scale=.98
    for col in range(5):
        cx=703+col*45*scale
        text(cx,283,["0","1","2","3","A"][col],13,700,"middle")
        for j in range(4):
            path=route(next(ports()),col,j)
            offset=path.points[1][0]-path.points[0][0]
            y=322+j*90*scale
            line(cx,y,cx+offset*scale,y,"#111",WIDTH*scale)
            line(cx+offset*scale,y,cx+offset*scale,296,"#111",WIDTH*scale)
        for r in range(7):
            y=322+r*PITCH*scale
            fill="#161616" if r%2==0 else "#bbb"
            put(f'<circle cx="{cx:g}" cy="{y:g}" r="{VIA*scale/2}" fill="{fill}"/>')
    for n,(title,subtitle) in enumerate((
        ("45 µm column pitch","10 µm via obstacle"),
        ("Four tracks per column","Offsets of ±12 and ±19 µm"),
        ("3 µm conductor width","4 µm minimum edge gap"),
        ("Back to the stack","Trunks continue upward"))):
        text(950,327+n*76,title,17,700)
        text(950,351+n*76,subtitle,15)
    line(675,624,1218,624,"#aaa")
    text(675,656,"The detail shows via obstacles beneath the landing pads.",15)
    text(675,681,"Black dots carry signals. Grey dots reserve power or return.",15)
    text(675,706,"The plan at left samples one trunk in every ten columns.",15)
    text(675,731,"Black bars mark full 200 × 40 landing fields.",15)
    line(40,769,1220,769)
    text(40,800,"8.089–8.283 mm planar length      /      194 µm spread      /      310 µm minimum field rim on the stack",18,700)
    text(40,828,"Geometric trial only. Stack pinout, via construction, return paths, timing and signal integrity require supplier data.",15)
    put("</g></svg>")
    return "\n".join(lines)+"\n"


def artifacts(data):
    summary=table(["stack","die","port","logic_x_um","logic_y_um","stack_x_um","stack_y_um",
                   "memory_grid_x_um","memory_grid_y_um","memory_shift_columns","rim_um","nets",
                   "min_length_um","max_length_um","spread_um","min_trace_gap_um","via_gap_bound_um"],
                  ([r["stack"],r["die"],r["port"],*r["logic_um"],*r["stack_um"],*r["memory_field_um"],
                    r["memory_shift_columns"],r["memory_rim_um"],r["nets"],r["min_length_um"],
                    r["max_length_um"],r["skew_span_um"],r["min_trace_edge_gap_um"],
                    r["min_trace_via_edge_bound_um"]] for r in data["per_stack"]))
    return {"results.json":json.dumps(data,indent=2,sort_keys=True)+"\n",
            "stacks.csv":summary,"escape.svg":diagram(data)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Recompute and compare the compact artifacts")
    parser.add_argument("--expand",type=Path,help="Write complete routes and sites in a new directory")
    args=parser.parse_args()
    data=evaluate()
    for name,value in artifacts(data).items():
        target=HERE/name
        if args.check or args.expand:
            check(target.read_text(encoding="utf-8")==value,"Stale "+name)
        else:
            target.write_text(value,encoding="utf-8",newline="\n")
    if args.expand:
        check(not args.expand.exists(),"Choose a new map directory")
        expand(args.expand)
    print(json.dumps(data["module"],indent=2))


if __name__=="__main__":
    main()
