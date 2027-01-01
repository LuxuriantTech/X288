"""Independent offline checks of R5 physical evidence, macro contacts and STA."""
from pathlib import Path
import collections, gzip, hashlib, json, re, sys, struct
import rails, signals

P=Path(__file__).resolve().parent
need=rails.require


def read(p):
    return json.loads(p.read_bytes())


def last(pattern,text):
    rows=re.findall(pattern,text,re.M)
    need(rows,pattern)
    return rows[-1]


def dig(raw):
    return hashlib.sha256(raw).hexdigest()


def unzip(p):
    return gzip.decompress(p.read_bytes())


def state(p):
    return p.read_text(encoding="utf-8")


def checks(path):
    item={}
    group=None
    for line in state(path).splitlines():
        if line.startswith("max "):group=line.replace(" ","_")
        if "(VIOLATED)" in line:
            need(group,"rule name missing")
            item[group]=item.get(group,0)+1
    return item


def timing(p,corner):
    log=state(p/f"routed-{corner}.log")
    need(f"COMPLETE {corner}" in log and "ERROR" not in log,"incomplete timing")
    need("SRAM_OUTS 320" in log,"missing SRAM pins")
    report=state(p/f"sram-routed-{corner}.rpt")
    need(report.count("Startpoint:")==2 and report.count("u_data")+report.count("u_parity")>=2,"SRAM paths")
    need("Found 0 partially unannotated drivers." in log,"partial RC annotation")
    seen=int(last(r"Found (\d+) unannotated drivers\.",log))
    # Dummy loads balance clock sinks. Verify the lack of connected outputs
    # directly in the routed Verilog before explaining any annotation gaps.
    unannotated=set(re.findall(r"^\s*(clkload\d+)/[XY]$",log,re.M))
    dummy=set(re.findall(r"sg13g2_\w+ (clkload\d+) \(\.A\([^)]+\)\);",unzip(p/"routed.v.gz").decode()))
    need(len(unannotated)==seen and unannotated==dummy,"unclassified RC coverage gap")
    data=dict(unannotated=seen,open_dummy_outputs=len(dummy),violations=checks(p/f"rules-routed-{corner}.rpt"))
    for name,key in (("setup","max"),("hold","min")):
        x=float(last(r"worst slack "+key+r" ([-.\d]+)",log))
        y=int(last(r"FAILURES "+key+r" (\d+)",log))
        need((x>=0)==(y==0),"timing sign")
        data[name+"_ns"]=x
        data[name+"_failures"]=y
    return data


def voltage(folder,level,macros,components,prefix=""):
    log=state(folder/f"{prefix}ir{level}.log")
    need("STA-2402" not in log and "ERROR" not in log,"unusable power activity")
    need(len(re.findall(r"^ASSUMED_MACRO_W ",log,re.M))==16,"macro power")
    loads={n.replace("\\",""):float(v) for n,v in re.findall(r"^ASSUMED_MACRO_W (\S+) (\S+)",log,re.M)}
    need(set(loads)==macros and all(v==level*(0.005 if k.endswith("u_data") else 0.002)
                                  for k,v in loads.items()),"load mapping")
    data=dict(macro_mw=round(1000*sum(loads.values())),vectorless_mw=round(1000*float(last(
        r"Total power +: (\S+) W",log)),3))
    for net in ("VDD","VSS"):
        need("All shapes on net "+net+" are connected." in log,"grid")
        part=log.split("Net              : "+net)[1].split("Net              : ")[0]
        worst=0
        count=0
        table={}
        known=set()
        found=set()
        pins={"VDD!","VDDARRAY!"} if net=="VDD" else {"VSS!"}
        path=folder/f"{prefix}{net}_{level}.csv.gz"
        with gzip.open(path,"rt",encoding="ascii") as f:
            need(f.readline().startswith("Instance,Terminal,Layer"),"power header")
            for line in f:
                inst,pin,_,_,_,v=line.strip().split(",")
                inst=inst.replace("\\","")
                mv=round(1000*(1.20-float(v) if net=="VDD" else float(v)),4)
                need(0<=mv<1200,"bad voltage")
                worst=max(worst,mv)
                if pin in pins:
                    need((inst,pin) not in found,"pin duplicate")
                    found.add((inst,pin))
                    table[inst+" "+pin]=mv
                else:need(pin==net and inst not in known,"unexpected rail or duplicate")
                known.add(inst)
                count+=1
        need(len(known)==components and count==components+(16 if net=="VDD" else 0),"power coverage")
        need(found=={(n,k) for k in pins for n in macros},"power terminals")
        est=1000*float(last(r"Worstcase IR drop: (\S+) V",part))
        need(abs(est-worst)<=max(.001,est*.005),"rounded voltage")
        data[net]=dict(rows=count,worst_mv=worst,macro_worst_mv=max(table.values()),terminals=table)
    return data


def gates(folder):
    event=unzip(P.parent/"tests/traces/c8_low_parallel.txt.gz")
    expected=b"".join(row for row in event.splitlines(keepends=True) if row.startswith((b"Z ",b"H ")))
    need(expected==(folder/"cell_readback.txt").read_bytes(),"functional cell readback")
    return dict(cycles=int(expected.splitlines()[0][2:]),readbacks=len(expected.splitlines())-1,sha256=dig(expected))


def gds_digest(path,counts):
    data=unzip(path)
    need(dig(data)==counts["sha256"],"GDS drift")
    need(data[:4]==b"\x00\x06\x00\x02" and data[-4:]==b"\x00\x04\x04\x00","GDS header or trailer")
    # Cross-check physical references in the stream without a layout tool.
    need(all(data.count(master.encode())>=9 for master in set(m[0] for m in counts["macros"])),"macro references")
    need(len(counts["macros"])==16 and counts["dbu"]==.001,"GDS scale")
    need(all(counts["top_shapes"].get(n,0)>0 for n in ("10/0","30/0","50/0","67/0","126/0","134/0")),"metal layers")


def layout(run,with_gds):
    p=P/run
    ident=read(p/"identity.json")
    for f in p.glob("*.gz"):
        if f.name.endswith(".gds.gz"):continue
        need(dig(unzip(f))==ident[f.stem],f.name)
    cells=state(p/"cells.txt")
    need(len(re.findall(r"RM_IHPSG13_1P_512x\S+ +8$",cells,re.M))==2,"SRAM mapping")
    data=dict(synthesized=int(last(r"Number of cells:\s+(\d+)",cells)),
              logic_um2=float(last(r"Chip area for module .*: ([-.\d]+)",cells)),
              global_violations=checks(p/"electrical.rpt"))
    if run!="memory":data["functional"]=gates(p)
    if run=="aligned":
        need("DRT-0418" not in state(p/"pins.log") and "PIN_CHECK_COMPLETE" in state(p/"pins.log"),"pin phase")
        need((p/"electrical1.rpt").stat().st_size==0,"global limits")
        global_text=unzip(p/"global.def.gz").decode()
        pg=rails.check(global_text,read(P/"landing.json"))
        need(pg==read(P/"connections.json"),"supply contact drift")
        members={m["name"] for m in pg["macros"]}
        nc=int(last(r"^COMPONENTS (\d+) ;",global_text))
        data["static_power"]={str(i):voltage(p,i,members,nc) for i in (1,3)}
    route=state(p/"route.log")
    markers=list(map(int,re.findall(r"Number of violations = (\d+)",route)))
    need(markers and "ROUTED 1" in route,"incomplete detailed routing")
    need((markers[-1]==0)==((p/"route.drc").stat().st_size==0),"marker file")
    text=unzip(p/"routed.def.gz").decode()
    data["signals"]=signals.endpoints(unzip(p/"routed.v.gz").decode(),text)
    pg=rails.check(text,read(P/"landing.json"))
    if run=="aligned":need(pg==read(P/"connections.json"),"routing changed SRAM landing")
    extent=last(r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \)",text)
    number=int(last(r"^COMPONENTS (\d+) ;",text))
    density=[[0]*48 for _ in range(48)]
    for x,y in re.findall(r"^\s*- \S+ sg13g2_\S+(?: \+ SOURCE \S+)? \+ PLACED \( (\d+) (\d+) \)",text,re.M):
        density[int(y)*48//int(extent[1])][int(x)*48//int(extent[0])]+=1
    need(sum(map(sum,density))==number-16,"cell coverage")
    data.update(components=number,die_um=[int(q)/1000 for q in extent],density=density,
                wire_um=int(last(r"Total wire length = (\d+) um",route)),vias=int(last(r"Total number of vias = (\d+)",route)),
                marker_history=markers,off_grid=route.count("DRT-0418"),skipped_rules=route.count("DRT-0349"),
                pg_strips=pg["strips"],pg_arrays=pg["via_arrays"],timing={c:timing(p,c) for c in ("typ","slow","fast")})
    if run!="memory":
        need(ident["global.v"]==ident["routed.v"],"gate evidence unrelated to routed netlist")
        members={m["name"] for m in pg["macros"]}
        data["extracted_power"]={str(i):voltage(p,i,members,number,"extracted_") for i in (1,3)}
    if run=="aligned":
        data["period41"]=frequency(p)
        need(data["timing"]["slow"]["setup_failures"]==12,"lost negative timing result")
    if with_gds:
        info=read(p/"layout.json")
        need(info["standard_cells"]+16==number and info["power_arrays"]==pg["via_arrays"],"stream-out counts")
        gds_digest(p/f"M12-R5-{run}.gds.gz",info)
        probe=read(p/"probe.json")
        need(probe["sha256"]==info["sha256"] and probe["top"]==info["top"],"probe input")
        need(probe["distinct_supply_components"]==2 and probe["pins"]=={
            "VDD!":448,"VDDARRAY!":384,"VSS!":448},"GDS supply count")
        need([row[:2] for row in probe["macros"]]==info["macros"],"probe transforms")
        need(all(c>0 for c in probe["geometry"].values()) and len(probe["geometry"])==7,"probe stack")
        data["gds_supplies"]=probe["pins"]
    return data


def frequency(p):
    original=state(p/"final.sdc")
    need(original.count("-period 40.0000 ")==1 and original.replace("-period 40.0000 ","-period 41.0000 ")==
         state(p/"sensitivity.sdc"),"more than the clock changed")
    failed=state(p/"slow-failures.rpt")
    need(failed.count("Startpoint: reset ")==failed.count("Startpoint:")==12 and
         len(set(re.findall(r"^Endpoint: (\S+)",failed,re.M)))==12 and failed.count("slack (VIOLATED)")==12,
         "failing endpoints")
    need("ENDPOINTS 12" in state(p/"fail40.log"),"40 ns diagnostic")
    result={}
    for corner in ("typ","slow","fast"):
        log=state(p/f"check41-{corner}.log")
        report=state(p/f"check41-{corner}.rpt")
        need("COMPLETE "+corner in log and "ERROR" not in log and "FAILURES max 0" in log and
             "FAILURES min 0" in log and report.count("slack (MET)")==2,"41 ns rerun")
        values={}
        for tag,k in (("max","setup_ns"),("min","hold_ns")):
            value=last("worst slack "+tag+r" ([-.\d]+)",log)
            need(value+"   slack (MET)" in report and float(value)>0,"41 ns slack")
            values[k]=float(value)
        values["violations"]=checks(p/f"rules41-{corner}.rpt")
        need(values["violations"]==checks(p/f"rules-routed-{corner}.rpt"),"electrical sensitivity")
        result[corner]=values
    return result


def collect():
    return {variant:layout(variant,variant!="initial") for variant in ("memory","initial","aligned")}


if __name__=="__main__":
    if not __debug__:raise SystemExit("Require regular Python checks.")
    records=collect()
    content=(json.dumps(records,indent=2,sort_keys=True)+"\n").encode()
    file=P/"results.json"
    if sys.argv[1:]==["--summarize"]:file.write_bytes(content)
    else:need(file.read_bytes()==content,"physical summary differs")
    print("Physical views, contacts, rail tables, routed records and timings verified.")
