"""Independent, standard-library checks of four archived trials. No EDA executable needed."""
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
    rowmap={}
    seen=set()
    counts=collections.Counter()
    line_type=""
    nroute=nsingle=nnets=nsites=0
    local=holds=all_holds=0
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
                # Fixed window is the union bounding rectangle of the 3.5 ns DRT markers.
                is_hold=name.startswith("hold")
                all_holds+=is_hold
                if 72670<=x<=112718 and 212824<=y<=233712:
                    local+=1
                    holds+=is_hold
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
    if width==238224 and height==238176:
        fields["hotspot"]={"dbu_bounds":[72670,212824,112718,233712],
                           "origins":local,"hold_origins":holds,"all_hold_origins":all_holds}
    return fields,unconnected,ballast_outputs


def evidence(p):
    text=(p/"extract.txt").read_text()
    pairs=(p/"classes.txt").read_text()
    sizes=json.loads((P/"cells.json").read_bytes())
    q,singletons,ballast=layout(p/"routed.def.gz",sizes)
    result={"placement":q}
    for key,pattern,kind in [
        ("mapped_cells",r"Number of cells:\s+(\d+)",int),
        ("mapped_um2",r"Chip area for module .*: ([\d.]+)",float),
        ("clock_buffers",r"Created (\d+) clock buffers",int),
        ("setup_ps",r"^worst slack max ([-\d.]+)",float),
        ("hold_ps",r"^worst slack min ([-\d.]+)",float),
        ("skew_ps",r"^\s*([-\d.]+) setup skew",float),
        ("tns_setup_ps",r"^tns max ([-\d.]+)",float),
        ("tns_hold_ps",r"^tns min ([-\d.]+)",float),
        ("route_length_um",r"^Total wire length = (\d+) um",int),
        ("route_vias",r"^Total number of vias = (\d+)",int),
        ("routed",r"^ROUTED (\d+)",int)]:
        result[key]=capture(pattern,text,kind)
    result["rule_history"]=list(map(int,re.findall(r"Number of violations = (\d+)",text)))
    result["skipped_enclosure"]=sorted(set(re.findall(r"DRT-0349.*layer (V\d+)",text)))
    result["reloaded"]={d:dict(worst_ps=capture("worst slack "+d+r" ([-\d.]+)",pairs),
                                      failing_paths=capture("FAILING "+d+r" (\d+)",pairs,int))
                        for d in ("min","max")}
    for d,mode in [("min","hold"),("max","setup")]:
        diff=abs(result["reloaded"][d]["worst_ps"]-result[mode+"_ps"])
        need(diff<2, "reloaded timing mismatch")
    need(result["routed"]==1 and result["rule_history"],"routing unfinished")
    violations=collections.Counter(s.split(":",1)[1].strip()
        for s in (p/"route.drc").read_text().splitlines() if s.startswith("violation type:"))
    result["drc_markers"]=sum(violations.values())
    result["drc_by_type"]=dict(sorted(violations.items()))
    need(result["rule_history"][-1]==result["drc_markers"],"DRT count")
    drc_grid=[[0]*64 for _ in range(64)]
    layers=collections.Counter()
    boxes=[]
    for x1,y1,x2,y2,layer in re.findall(
        r"bbox = \(([-.\d]+), ([-.\d]+)\) - \(([-.\d]+), ([-.\d]+)\) on Layer (\S+)",
        (p/"route.drc").read_text()):
        x=int(32*(float(x1)+float(x2))/q["width_um"])
        y=int(32*(float(y1)+float(y2))/q["height_um"])
        need(0<=x<64 and 0<=y<64,"DRT coordinates")
        drc_grid[y][x]+=1
        layers[layer]+=1
        boxes.append([round(float(v)*2000) for v in (x1,y1,x2,y2)])
    need(sum(layers.values())==result["drc_markers"],"DRT locations")
    result["drc_by_layer"]=dict(sorted(layers.items()))
    if p.name=="corrected":
        q["violations"]=drc_grid
        bounds=[op(v) for op,v in zip((min,min,max,max),zip(*boxes),strict=True)]
        need(bounds==q["hotspot"]["dbu_bounds"],"DRT analysis bounds")
    r=P.parent/"rtl"
    if p.name not in ("lane","feedback"):
        expect=json.loads((r/"results.json").read_bytes())["pass_log"]
        need(q["sequential"]==7536 and len(expect)==12,"chiplet register count")
    else:
        sub="bf16" if p.name=="lane" else "feedback"
        lane=json.loads((r/sub/"results.json").read_bytes())
        expect=["PASS cycles=%s checked=%s"%(lane["cycles"],lane["checked"])]
        need(q["sequential"]==(206 if p.name=="lane" else 345),"lane register count")
    need((p/"gates.txt").read_text().splitlines()==expect,"functional replay lines")
    period=3500 if p.name=="corrected" else 1000
    result["period_ps"]=period
    need(("create_clock -name core_clk -period %d"%period) in (p/"constraints.sdc").read_text(),"period")
    rc=(p/"extraction.txt").read_text()
    unannotated=set(re.findall(r"^ (\S+/\w+)$",rc,re.M))
    need(len(unannotated)==capture(r"Found (\d+) unannotated drivers",rc,int),"driver count")
    need("Found 0 partially unannotated drivers" in rc,"partial annotation")
    need(unannotated<=singletons|ballast, "missing driver with load")
    need(capture(r"Extract (\d+) nets,",rc,int)==q["nets"],"RCX net count")
    result["extracted"]=dict(unloaded_outputs=len(unannotated & singletons),
       dummy_outputs=len(unannotated & ballast),
       setup_ps=capture(r"^worst slack max ([-\d.]+)",rc),
       hold_ps=capture(r"^worst slack min ([-\d.]+)",rc),
       failing_setup=capture(r"^FAILING max (\d+)",rc,int),
       failing_hold=capture(r"^FAILING min (\d+)",rc,int))
    for k in ("setup","hold"):
        need((result["extracted"][k+"_ps"]<0)==(result["extracted"]["failing_"+k]>0),"sign of slack")
    shifts={}
    sweep=(p/"stress.txt").read_text().splitlines()
    need(len(sweep)==15,"derating report length")
    x=result["extracted"]
    for i,shift in enumerate(("0.01","0.03","0.05")):
        lines=sweep[5*i:5*i+5]
        need(lines[0]=="SENSITIVITY "+shift,"derating point")
        trial={}
        for j,k in enumerate(("max","min")):
            mode=("setup" if k=="max" else "hold")
            slack=capture(r"^worst slack "+k+r" ([-\d.]+)$",lines[1+j])
            tns=capture(r"^tns "+k+r" ([-\d.]+)$",lines[3+j])
            need(slack<=x[mode+"_ps"] and tns<=0, "derated timing direction")
            need((slack>=0)==(tns==0), "negative slack summary")
            trial[mode+"_ps"]=slack
            trial[mode+"_tns_ps"]=tns
        shifts[shift]=trial
        x=trial
    result["cell_delay_sensitivity"]=shifts
    need(len(result["skipped_enclosure"])==8,"missing notices")
    with gzip.open(p/"routed.def.gz","rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    need("ROUTED_HASH "+digest in text,"design identity")
    return result


def pack():
    data={}
    for trial in ["lane","chiplet","corrected","feedback"]:
        x=evidence(P/trial)
        if "violations" in x["placement"]:
            data[trial+"_violations"]=x["placement"].pop("violations")
        for k in ("occupancy","registers"):
            data[trial+"_"+k]=x["placement"].pop(k)
        data[trial]=x
    maps={k:data.pop(k) for k in list(data) if "_" in k}
    return {"results.json":json.dumps(data,indent=2)+"\n","density.json":json.dumps(maps,separators=(",",":"))+"\n"}


if __name__=="__main__":
    for name,payload in pack().items():
        if sys.argv[1:]==["--write"]:
            (P/name).write_bytes(payload.encode())
        else:
            need((P/name).read_bytes()==payload.encode(),name)
    print("All four GT2N layouts, timing extracts, path counts and functional logs checked.")

