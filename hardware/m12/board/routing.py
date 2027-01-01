"""Read the actual KiCad copper and compare paths with the generated netlist."""
import argparse
from collections import Counter, defaultdict
from bisect import bisect_right
from pathlib import Path
import math
import csv
import json
import re
import layout
from generate import layer

HERE = Path(__file__).resolve().parent


def need(ok,message):
    if not ok:
        raise ValueError(message)


def point(x,y):
    return round(float(x)-110,6),round(float(y)-145,6)


def extract(path,design):
    raw=Path(path).read_bytes().replace(b"\r",b"")
    tracks=Counter()
    vias=Counter()
    wanted=Counter((net,layer(plane),w,(x,y),(a,b)) for net,plane,w,x,y,a,b in design["traces"])
    for kind in ("segment","via"):
        for m in re.finditer(rb"\n\t\("+kind.encode()+rb"\n(.*?)\n\t\)",raw,re.S):
            src=m[1].decode("utf-8")
            def fields(key):
                return re.search(r"\("+key+r" ([^\)]+)\)",src)[1].replace('"',"").split()
            net,=fields("net")
            if kind=="segment":
                tracks[net,fields("layer")[0],float(fields("width")[0]),point(*fields("start")),
                       point(*fields("end"))]+=1
            else:
                need(fields("layers")==["F.Cu","B.Cu"],"via span")
                need(fields("size")==["0.48"] and fields("drill")==["0.25"],"drill stack")
                vias[net,*point(*fields("at"))]+=1
    need(tracks==wanted,"routed track mismatch")
    need(vias==Counter(map(tuple,design["vias"])),"via mismatch")
    zones=Counter()
    plane=None
    starts=[m.start() for m in re.finditer(rb"\n\t\(zone\n",raw)]
    for s,e in zip(starts,starts[1:]+[len(raw)]):
        hdr=raw[s:s+600]
        net,l=re.search(rb'\(net "(.*?)"\)\s+\(layer "(.*?)"\)',hdr).groups()
        zones[net.decode(),l.decode()]+=1
        need(raw.count(b"(filled_polygon",s,e)>0,"unfilled plane")
        if l==b"In1.Cu":
            need(net==b"GND" and raw.count(b"(filled_polygon",s,e)==1,"L2 return reference")
            part=raw[raw.index(b"(filled_polygon",s,e):e]
            plane=[point(a,b) for a,b in re.findall(rb"\(xy ([\d.]+) ([\d.]+)\)",part)]
    need(zones==Counter((n,layer(i)) for n,i,*_ in design["zones"]),"zone list")
    need(plane and len(plane)>4,"no return polygon")
    return tracks,vias,plane


def projection(plane,vias,samples):
    # Even-odd fill on horizontal scanlines. Remove actual drill apertures
    # separately since ground holes can be embedded in their own plane.
    scan={y:[] for y in samples}
    ys=sorted(scan)
    for (a,b),(x,y) in zip(plane,plane[1:]+plane[:1]):
        if b==y or min(b,y)>ys[-1] or max(b,y)<=ys[0]:
            continue
        if b>y:
            a,b,x,y=x,y,a,b
        for index in range(bisect_right(ys,b)-int(b in scan),
                           bisect_right(ys,y)-int(y in scan)):
            w=ys[index]
            scan[w].append(a+(w-b)*(x-a)/(y-b))
    checked=missing=0
    holes=defaultdict(list)
    for _,x,y in vias:
        holes[int(y)].append((x,y))
    for y,xs in samples.items():
        edges=sorted(scan[y])
        need(len(edges)%2==0,"unpaired polygon edge")
        nearby=[(a,b) for k in range(int(y)-1,int(y)+2) for a,b in holes[k] if abs(b-y)<.125]
        for x in xs:
            checked+=1
            if (bisect_right(edges,x)%2==0 or any((x-a)**2+(y-b)**2<.125**2 for a,b in nearby)):
                missing+=1
    return dict(reference_layer="In1.Cu",net="GND",sample_pitch_max_mm=.1,
                sampled_track_points=checked,missing=missing)


def analyze(path):
    d=layout.build()
    tracks,vias,plane=extract(path,d)
    sample=defaultdict(list)
    by_net=defaultdict(list)
    for (net,l,w,p,q),qty in tracks.items():
        if l=="F.Cu":
            need(qty==1 and w==.13,"serial geometry")
            by_net[net].append((p,q))
            steps=math.ceil(math.dist(p,q)/.1)
            for i in range(steps+1):
                y=round(p[1]+(q[1]-p[1])*i/steps,7)
                sample[y].append(p[0]+(q[0]-p[0])*i/steps)
    pads=defaultdict(list)
    for p in d["components"]:
        for _,n,x,y,*_ in p["pads"]:
            if n in by_net:
                pads[n].append((p["ref"],(x,y)))
    def leg(net):
        parts=by_net.pop(net)
        left=sum(math.dist(*a) for a in parts)
        degree=Counter(t for a in parts for t in a)
        need(len(pads[net])==2 and all(degree[p]==1 for _,p in pads[net]),"serial terminals")
        graph=defaultdict(set)
        for a,b in parts:
            graph[a].add(b)
            graph[b].add(a)
        seen=set()
        todo=[pads[net][0][1]]
        while todo:
            p=todo.pop()
            if p not in seen:
                seen.add(p)
                todo.extend(graph[p])
        need(seen==set(degree) and len(parts)==len(seen)-1 and max(degree.values())<=2,
             "branch or discontinuity")
        return left
    lengths=defaultdict(set)
    delta=0
    for pair in d["pairs"]:
        nets=[]
        for r in pair["legs"]:
            a=leg(r["near"])
            if r["capacitor"]:
                a+=leg(r["far"])
            need(abs(a-r["copper_mm"])<.000001,"length mismatch")
            nets.append(a)
            lengths[pair["end"]+("_TX" if r["capacitor"] else "_direct")].add(round(a,6))
        delta=max(delta,abs(nets[1]-nets[0]))
    need(not by_net and delta<1e-6 and len(d["pairs"])==49,"serial set or skew")
    need(not any(n in pads for n,_,_ in vias),"serial via")
    check=projection(plane,vias,sample)
    need(check["missing"]==0,"reference plane gap at sampled signal point")
    return dict(components=len(d["components"]),nets=len(d["net_counts"]),
                contacts=sum(d["net_counts"].values()),tracks=sum(tracks.values()),
                vias=sum(vias.values()),planes=len(d["zones"]),layers=len(d["layers"]),
                serial_pairs=len(d["pairs"]),serial_vias=0,polarity_delta_mm=round(delta,6),
                copper_lengths_mm={k:sorted(v) for k,v in sorted(lengths.items())},
                projection=check,package_paths=host(d),fabrication_allowed=False)


def host(design):
    # One device, one active endpoint. Compare four candidate source locations
    # up to U1's contact row alone. The PCB segment starts after that boundary.
    with (HERE.parent/"die/interfaces.csv").open(encoding="utf-8") as f:
        rows=[r for r in csv.DictReader(f) if r["port"]=="HOST"]
    pins=[(x,-y) for _,n,x,y,*_ in design["components"][0]["pads"]
          if n.startswith("PCIE_")]
    need(len(pins)==64 and len(rows)==4,"package host endpoints")
    answer={}
    for row in rows:
        a,b=float(row["x_mm"]),float(row["y_mm"])
        l1=[abs(x-a)+abs(y-b) for x,y in pins]
        straight=[math.dist((a,b),target) for target in pins]
        answer[row["die"]]=dict(active_in_reference=row["active"]=="True",
             mean_direct_mm=round(sum(straight)/64,3),max_direct_mm=round(max(straight),3),
             mean_manhattan_mm=round(sum(l1)/64,3),max_manhattan_mm=round(max(l1),3))
    need([k for k,r in answer.items() if r["active_in_reference"]]==["Q2"],"R1 endpoint")
    need(answer["Q2"]["mean_direct_mm"]<answer["Q0"]["mean_direct_mm"],"host selection")
    return answer


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    saved=HERE/"routing.json"
    d=analyze(HERE/"kicad/M12.kicad_pcb")
    if args.check:
        need(d==json.loads(saved.read_bytes()),"stale copper summary")
    else:
        saved.write_text(json.dumps(d,indent=2)+"\n",encoding="utf-8",newline="\n")
    print(json.dumps(d["projection"]))
