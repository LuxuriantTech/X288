"""Independent, standard-library checks of the archived R3 trials. No EDA executable needed."""
from __future__ import annotations
from pathlib import Path
import collections, gzip, hashlib, json, re, sys, itertools
P=Path(__file__).resolve().parent


def need(ok,why):
    if not ok:
        raise ValueError(why)


def capture(pattern, text, cast=float):
    xs=re.findall(pattern,text,flags=re.M)
    need(xs,pattern)
    return cast(xs[-1])


def layout(zipped, sizes):
    """Check all actual placements against row extents, site alignment and each other."""
    fields={}
    groups=collections.Counter()
    rowmap={}
    seen=set()
    counts=collections.Counter()
    line_type=""
    nroute=nsingle=nnets=nsites=0
    unconnected=set()
    ballast_outputs=set()
    grid,clock=([[0]*64 for _ in range(64)] for _ in range(2))
    match=re.compile(r'^\s*-\s+(\S+)\s+(\S+)(?: \+ SOURCE \w+)? \+ PLACED \( (\d+) (\d+) \) (\w+) ;')
    with gzip.open(zipped,"rt",encoding="ascii") as fh:
        for line in fh:
            if line_type=="COMPONENTS":
                if line.startswith("END"):
                    line_type=""
                    continue
                m=match.match(line)
                need(m,line[:105])
                name,cell,sx,sy,rot=m.groups()
                x,y=int(sx),int(sy)
                need(name not in seen and cell in sizes,"instance")
                seen.add(name)
                counts[cell]+=1
                if name.startswith("clkload"):
                    ballast_outputs.add(name+"/Y")
                left,limit,orientation,items=rowmap[y]
                span,rise=sizes[cell]
                end=x+span
                need(x>=left and end<=limit and rot==orientation and (x-left)%84==0, "illegal cell placement")
                grid[64*y//height][64*x//width]+=1
                if "dff" in cell:
                    clock[64*y//height][64*x//width]+=1
                for dy in range(0,rise,288):
                    rowmap[y+dy][3].append((x,end))
                nsites+=(span//84)*(rise//288)
            elif line_type=="NETS":
                if line.startswith("END"):
                    break
                if line.startswith("    - "):
                    nnets+=1
                    if line.rstrip().endswith(";"):
                        need(line.count("( ")==1, "multi-terminal net without route")
                        nsingle+=1
                        parts=line.split("( ",1)[1].split(" )",1)[0].split()
                        unconnected.add("/".join(parts))
                if "clkload" in line:
                    need(not re.search(r"\( clkload\d+ Y \)",line),"clock dummy loaded")
                elif "+ ROUTED " in line:
                    nroute+=1
            elif line.startswith("ROW "):
                f=line.split()
                x,y=int(f[3]),int(f[4])
                need(f[10:13]==["STEP","84","0"] and f[8:10]==["BY","1"],"site")
                rowmap[y]=(x,x+int(f[7])*84,f[5],[])
            elif line.startswith("DIEAREA "):
                width,height=map(int,line.split()[6:8])
            elif line.startswith("UNITS "):
                need(line.split()[3]=="2000","DBU")
            elif line.startswith(("COMPONENTS ","PINS ","NETS ")):
                k,n,_=line.split()
                fields[k.lower()]=int(n)
                line_type=k
    need(len(seen)==fields["components"],"missing placement")
    need(nnets==fields["nets"]==nroute+nsingle,"incomplete route census")
    for y,(a,b,orient,items) in rowmap.items():
        prev=a
        for x,right in sorted(items):
            need(x>=prev,"cell overlap")
            prev=right
    need(all(b-a==288 for a,b in itertools.pairwise(sorted(rowmap))),"row spacing")
    fields.update(width_um=width/2000,height_um=height/2000,rows=len(rowmap),
                  sequential=sum(map(sum,clock)),single_terminal=nsingle,nets_with_geometry=nroute,
                  occupied_cell_area_um2=round(nsites*.042*.144,6),occupancy=grid,registers=clock)
    return fields,unconnected,ballast_outputs



TARGETS=("core","tile","control","engine")
ROOT=P.parent
R2=next((x for x in (ROOT.parent/"m12-r2",ROOT.parent/"X288-M12-R2") if x.is_dir()),None)


def digest_gz(file):
    with gzip.open(file,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def timing(log):
    pairs={}
    chunks=re.split(r"^SENSITIVITY 0\.0([135])\s*$",log,flags=re.M)
    need(len(chunks)==7 and chunks[1::2]==["1","3","5"],"derating sweep")
    for factor,part in zip(("0","1","3","5"),chunks[::2],strict=True):
        row=pairs[factor]={}
        for mode,dirn in (("setup","max"),("hold","min")):
            slack=capture(r"^worst slack "+dirn+r" ([-\d.]+)$",part)
            tns=capture(r"^tns "+dirn+r" ([-\d.]+)$",part)
            row[mode+"_ps"]=slack
            row[mode+"_tns_ps"]=tns
            need(tns<=0 and ((slack>=0)==(tns==0)),"total slack")
            if factor=="0":
                fails=capture(r"^FAILING "+dirn+r" (\d+)$",part,int)
                row[mode+"_failures"]=fails
                need((slack<0)==(fails>0),"timing signs")
            else:
                need(slack<=prior[mode+"_ps"],"timing sensitivity direction")
        prior=row
    return pairs


def check_gate(target,lines):
    if target in ("tile","core"):
        result=json.loads((ROOT/target/"results.json").read_bytes())
        expected=["GATE "+result["simulator_pass_line"]]
    else:
        folder=ROOT/"engine" if target=="engine" else R2/"rtl"
        expected=json.loads((folder/"results.json").read_bytes())["pass_log"]
        need(len(expected)==(12 if target=="control" else 20),"stimulus count")
    need(lines==expected,target+" gate results")


def evidence(target):
    p=P/target
    rpt=(p/"routing.txt").read_text(encoding="ascii")
    rc=(p/"extraction.txt").read_text(encoding="ascii")
    paths=(p/"extracted.rpt").read_text(encoding="ascii")
    sdc=(p/"constraints.sdc").read_text(encoding="ascii")
    markers=(p/"route.drc").read_text(encoding="ascii")
    check_gate(target,(p/"gates.txt").read_text().splitlines())
    hashes={k:digest_gz(p/(k+".gz")) for k in ("routed.v","routed.def")}
    need(hashes==json.loads((p/"identity.json").read_bytes()),"archived layout identity")
    q,unused,dummies=layout(p/"routed.def.gz",json.loads((P/"cells.json").read_bytes()))
    period=1000 if target in ("core","tile") else 3500
    need(capture(r"^create_clock -name core_clk -period ([\d.]+)",sdc)==period,"period")
    for mode,n in (("setup",45),("hold",15)):
        need(capture("^set_clock_uncertainty -"+mode+r" ([\d.]+)",sdc)==n,"clock margin")
    hist=list(map(int,re.findall(r"Number of violations = (\d+)",rpt)))
    errors=collections.Counter(re.findall(r"^violation type: (.+)$",markers,flags=re.M))
    need(hist and hist[-1]==sum(errors.values()),"router count")
    need(capture("^ROUTED ([01])",rpt,int)==1,"unfinished routing")
    skipped=sorted(set(re.findall(r"DRT-0349.*layer (V\d+)",rpt)))
    need(skipped==[f"V{i}" for i in range(1,9)],"skipped enclosure record")
    unannotated=set(re.findall(r"^ (\S+/\w+)$",rc,re.M))
    need(len(unannotated)==capture(r"Found (\d+) unannotated drivers",rc,int),"driver count")
    need("Found 0 partially unannotated drivers" in rc,"partial annotation")
    need(unannotated<=unused|dummies,"unannotated driver has a load")
    need(capture(r"Extract (\d+) nets,",rc,int)==q["nets"],"RC extraction census")
    t=timing(rc)
    for mode,dirn in (("setup","max"),("hold","min")):
        path=[a for a in paths.split("Startpoint: ")[1:] if "Path Type: "+dirn in a]
        need(len(path)==1,mode+" path class")
        need(capture(r"^\s*([-.\d]+) +slack \(",path[0])==t["0"][mode+"_ps"],"path report")
    trial=dict(period_ps=period,placement=q,
          estimate_ps={k:capture("^worst slack "+j+r" ([-\d.]+)",rpt) for k,j in
                       (("setup","max"),("hold","min"))},extracted=t,
          marker_history=hist,markers=sum(errors.values()),marker_classes=dict(sorted(errors.items())),
          wire_um=capture("^Total wire length = (\\d+) um",rpt,int),
          vias=capture("^Total number of vias = (\\d+)",rpt,int),
          skipped_layers=skipped,unloaded_outputs=len(unused & unannotated),
          clock_dummies=len(unannotated & dummies),
          electrical_report_empty=not bool((p/"electrical.rpt").read_bytes().strip()))
    trial["nominal_screen"]=(not trial["markers"] and trial["electrical_report_empty"]
                    and min(t["0"][m+"_ps"] for m in ("setup","hold"))>=0)
    return trial


def cross_checks(data):
    trials=json.loads((P/"trials.json").read_bytes())
    for name,key in zip(TARGETS,("c3","t4","b6","e12"),strict=True):
        target=data[name]
        r=trials[key]
        need(r["routed"] and not r["errors"] and r["route_markers"]==target["marker_history"],"DRT history")
        need("set_timing_derate" not in (P/name/"constraints.sdc").read_text(),"derates in nominal SDC")
        for mode in ("setup","hold"):
            need(r["slack_ps"][mode]==[a[mode+"_ps"] for a in target["extracted"].values()],"trial slack")
    for name,key,report in (("engine","e4","initial_rcx.txt"),("control","b3","initial_rcx.txt"),
                            ("engine","e11","first_repair_rcx.txt")):
        values=timing((P/name/report).read_text(encoding="ascii"))
        for mode in ("setup","hold"):
            need(trials[key]["slack_ps"][mode]==[a[mode+"_ps"] for a in values.values()],"repair history")
    periods=json.loads((P/"periods.json").read_bytes())
    require_points={"core":[1000,950,900],"tile":[1000,950,900,850],
                    "control":[3750,3600,3500,3000,1000],
                    "engine":[3500,3000,2850,2800,2750,1000],"engine_5":[3500,2850,2800]}
    need(set(periods)==set(require_points),"period groups")
    for label,rows in periods.items():
        name,_,shift=label.partition("_")
        d=data[name]
        base=d["extracted"][shift or "0"]
        need([a["period_ps"] for a in rows]==require_points[label],"period coverage")
        prior=-1
        for a in rows:
            expected=base["setup_ps"]+a["period_ps"]-d["period_ps"]
            need(abs(expected-a["setup_ps"])<=0.003 and a["hold_ps"]==base["hold_ps"],"clock sensitivity")
            for mode in ("setup","hold"):
                count=a[mode+"_failures"]
                need(type(count) is int and 0<=count<=20000 and
                     ((count>0)==(a[mode+"_ps"]<0)),"endpoint counts")
                if not shift and a["period_ps"]==d["period_ps"]:
                    need(base[mode+"_failures"]==count,"base endpoint count")
            need(prior<=a["setup_failures"],"nonmonotonic setup failures")
            prior=a["setup_failures"]


def build(keys=TARGETS):
    data,maps={},{}
    for name in keys:
        v=evidence(name)
        for k in ("registers","occupancy"):
            maps[name+"_"+k]=v["placement"].pop(k)
        data[name]=v
    if keys==TARGETS:cross_checks(data)
    return {"results.json":json.dumps(data,indent=2)+"\n",
            "density.json":json.dumps(maps,separators=(",",":"))+"\n"}


if __name__=="__main__":
    if not __debug__:raise SystemExit("use Python without optimization")
    for name,data in build().items():
        if sys.argv[1:]==["--write"]:
            (P/name).write_bytes(data.encode())
        else:
            need((P/name).read_bytes()==data.encode(),"stale "+name)
    print("Physical evidence reproduced. This checks reports and coverage, not manufacturing readiness.")
