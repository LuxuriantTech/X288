"""Concurrent and serial replay. The HDL sees descriptors, no reference answers."""
from pathlib import Path
import collections, gzip, hashlib, json, os, shutil, struct, subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
P=ROOT/"tests"
sys.path.insert(0,str(ROOT/"workload"))
import program

POLICY=("serial_reserved","parallel_reserved","serial_all","borrow_2_2",
        "borrow_3_1","striped_2_2","striped_3_1","single_context")
SOURCES=sorted((ROOT/"rtl").glob("*.v"))


def need(x,reason):
    if not x:raise ValueError(reason)


def flatten(d):
    return [(s["label"],cmd,y,int(i+1==len(s["jobs"]))) for part in ("train","infer")
            for s in d[part] for i,(cmd,y) in enumerate(s["jobs"])]


def drive(d):
    jobs=flatten(d)
    image=sorted(d["initial"].items())
    readback=sorted({cmd>>24 & 4095 for _,cmd,_,_ in jobs})
    ntrain=sum(len(s["jobs"]) for s in d["train"])
    header=f"{len(image)} {ntrain} {len(jobs)-ntrain} {len(readback)}\n"
    buf=header+"".join(f"{a} {v:08x}\n" for a,v in image)
    buf+="".join(f"{cmd:020x} {end}\n" for _,cmd,_,end in jobs)
    return (buf+"".join(f"{a}\n" for a in readback)).encode()


def compile_rtl(folder,bank=0,sources=None,defines=()):
    if sources is None:sources=SOURCES
    subprocess.run(["iverilog","-g2012","-s","tb_run","-P",f"tb_run.HASH={bank}",
                    *["-D"+x for x in defines],"-o","sim.vvp",*sources,P/"tb_run.sv"],
                   cwd=folder,check=True,timeout=120)


def simulate(folder,mode):
    f=folder/"trace.txt"
    result=subprocess.run(["vvp","sim.vvp","+MODE="+str(mode)],cwd=folder,
                          check=True,timeout=240,stdout=subprocess.PIPE,text=True)
    need("PASS cycles=" in result.stdout,"incomplete simulation")
    return f.read_bytes().replace(b"\r\n",b"\n")


def job_order(d,variant):
    """Permute only independent jobs inside a stage. Stable across interpreters."""
    if not variant:return d
    z={"initial":d["initial"]}
    for kind in ("train","infer"):
        z[kind]=[]
        for stage in d[kind]:
            jobs=sorted(stage["jobs"],key=lambda x: hashlib.sha256(
                f"X288-order-{variant}-{stage['label']}-{x[0]:020x}".encode()).digest())
            z[kind].append({"label":stage["label"],"jobs":jobs})
    return z


def short_program(d):
    """One full 16-example training update and three 10-class inferences."""
    r={"train":d["train"][:6],"infer":[dict(label="digit_logits",jobs=d["infer"][0]["jobs"][:30])]}
    uses=set()
    for _,word,_,_ in flatten(r):
        for kind,addr in accesses(word):
            if kind=="R":uses.add(addr)
    r["initial"]={a:v for a,v in d["initial"].items() if a in uses}
    return r


def accesses(cmd):
    a,b,d,g=(cmd>>s & 4095 for s in (0,12,24,36))
    n,da,db,f=(cmd>>s & 255 for s in (48,56,64,72))
    return ([("R",d)] if f & 2 else [])+[
        entry for k in range(n) for entry in (("R",a+k*da),("R",b+k*db))
        ]+([("R",g)] if f & 16 else [])+[("W",d)]


def gate_replay(folder,sources):
    d=short_program(program.build())
    (folder/"drive.txt").write_bytes(drive(d))
    compile_rtl(folder,0,sources,("CELL_NETLIST","EXTERNAL_RAM"))
    return simulate(folder,6)


def check_short(raw):
    d=short_program(program.build())
    jobs=flatten(d)
    image={cmd>>24 & 4095:v for _,cmd,v,_ in jobs}
    live={}
    issued=set()
    finished=set()
    seen={}
    last_cycle=0
    z=None
    for line in raw.decode("ascii").splitlines():
        p=line.split()
        if p[0]=="H":
            addr=int(p[1]);value=int(p[2],16)
            need(z and addr not in seen and value==image[addr],"gate readback")
            seen[addr]=value
        elif p[0]=="Z":
            need(not z and int(p[1])==last_cycle+1,"gate terminal")
            z=int(p[1])
        else:
            c,lane=map(int,p[1:3])
            need(not z and c>=last_cycle and 0<=lane<16,"gate time")
            last_cycle=c
            if p[0]=="C":
                idx=int(p[3])
                need(idx not in issued and lane not in live,"gate launch")
                live[lane]=idx
                issued.add(idx)
            else:
                need(p[0]=="D" and lane in live,"gate completion")
                finished.add(live.pop(lane))
    need(issued==finished==set(range(len(jobs))) and seen==image and not live,"gate coverage")
    return dict(cycles=z,checked_words=len(seen),jobs=len(jobs),inputs=len(d["initial"]),
                events_sha256=hashlib.sha256(raw).hexdigest(),
                stimulus_sha256=hashlib.sha256(drive(d)).hexdigest())


def digest(x):
    return hashlib.sha256(x).hexdigest()


def fp32(x):
    return struct.unpack(">f",x.to_bytes(4,"big"))[0]


def learning(stores,initial):
    ref=program.trace_map()
    n=ref["train"]
    params=n["parameters"]
    ids=sum(params["w1"],[])+params["b1"]+params["w2"]+[params["b2"]]
    need(len(ids)==len(set(ids))==25,"parameter coverage")
    previous=[initial[a] for a in ids]
    touched=set()
    steps=[]
    for step in n["steps"]:
        score=stores[step["score_stage"]]
        pred=[1 if fp32(score[a])>0 else -1 for a in n["score"]]
        actual=fp32(stores[step["sse_stage"]][n["sse"]])/(2*len(n["targets"]))
        changes=0
        if step["update_stage"] is not None:
            current=[stores[step["update_stage"]][a] for a in ids]
            indices=[i for i in range(len(ids)) if current[i]!=previous[i]]
            changes=len(indices)
            touched.update(indices)
            previous=current
        steps.append(dict(step=step["step"],loss=actual,
                     correct=sum(a==b for a,b in zip(pred,n["targets"],strict=True)),
                     changed_parameters=changes))
    it=ref["infer"]
    logits=stores[it["stage"]]
    pred=[]
    for row in it["logits"]:
        y=[(logits[x]^0x80000000)-0x80000000 for x in row]
        pred.append(y.index(max(y)))
    errors=[{"sample":i,"target":a,"predicted":b} for i,(a,b) in enumerate(
            zip(it["targets"],pred,strict=True)) if a!=b]
    need(len(touched)==25 and steps[-1]["loss"]<steps[0]["loss"],"missing training")
    return dict(training=steps,parameters_updated=len(touched),inference_correct=len(pred)-len(errors),
                inference_count=len(pred),errors=errors,
                final_parameters_sha256=digest(b"".join(x.to_bytes(4,"big") for x in previous)))


def analyze(d,raw,bank,mode,dispatch=False):
    """Check a live or archived event stream independently of the SV driver."""
    jobs=flatten(d)
    need(len(jobs)==4029,"unexpected workload")
    cut=sum(len(s["jobs"]) for s in d["train"])
    command=[cmd for _,cmd,_,_ in jobs]
    paths=[accesses(x) for x in command]
    live={}; stage=[None,None]; active=[0,0]; first=[None,None]; end=[0,0]
    next_id=[0,cut]; limits=[cut,len(jobs)]; closed=[False,False]
    held={}; stores=collections.defaultdict(dict); last_writer={}
    previous=-1; memory={}; known=set(d["initial"]); host={}
    r=w=stall=peer=mac=dot=0
    busy=[set(),set()]
    cores=[0]*4; grants=[0]*4; waits=[0]*4
    banks=[0]*4
    all_acc=collections.Counter()
    max_live=0; z=None
    issue=set(); commands=set(); port=set(); occupied=set()
    per_cycle=collections.Counter()
    stage_last={}
    for line in raw.splitlines():
        p=line.split()
        op=p[0]
        if op==b"H":
            a=int(p[1]);v=int(p[2],16)
            need(z and a not in host and memory[a]==v,"host readback mismatch")
            host[a]=v
            continue
        need(z is None,"activity after final completion")
        cycle=int(p[1])
        need(previous<=cycle<500000,"out-of-order event")
        if op==b"Z":
            need(cycle==previous+1 and not live and not held,"bad drain")
            z=cycle
            continue
        lane=int(p[2]); c=lane//4
        need(0<=lane<16,"lane")
        if cycle!=previous:
            issue.clear();port.clear();occupied.clear();commands.clear()
            previous=cycle
        if op==b"C":
            idx=int(p[3]);stream=int(idx>=cut)
            need(lane not in live and lane not in commands and idx==next_id[stream] and idx<limits[stream],"launch")
            if mode in (0,2):need(not active[1-stream] and (stream==0 or next_id[0]==cut),"serial overlap")
            if not dispatch and mode in (0,1,7):need(stream==int(lane>=8),"reservation")
            if not dispatch and mode==7:need(lane%4==0,"single context")
            if first[stream] is None:first[stream]=cycle
            label,cmd,_,last=jobs[idx]
            if stage[stream]!=label:
                need(active[stream]==0 and stage_last.get(stream,-1)<cycle,"stage barrier")
                closed[stream]=False
                stage[stream]=label
            need(not closed[stream],"job after barrier")
            closed[stream]=bool(last)
            active[stream]+=1;next_id[stream]+=1
            live[lane]=[idx,0,0,cycle]
            commands.add(lane)
            max_live=max(max_live,len(live))
            continue
        need(lane in live,"event without live descriptor")
        record=live[lane];idx,k,n,start=record
        stream=int(idx>=cut)
        label,cmd,expected,_=jobs[idx]
        count=cmd>>48 & 255
        need(cycle>start,"zero-time result")
        if op==b"D":
            need(k==len(paths[idx]) and n==count+1,"unfinished descriptor")
            active[stream]-=1
            end[stream]=cycle+1
            if closed[stream] and not active[stream]:stage_last[stream]=cycle
            del live[lane]
        elif op==b"A":
            code=int(p[3])
            need(c not in issue and n<=count and code==(0 if not n else 1+stream),"core issue")
            issue.add(c)
            record[2]+=1
            if n:
                busy[stream].add(cycle)
                cores[c]+=1
                mac+=int(code==1)
                dot+=int(code==2)
                all_acc[cycle]+=1
        else:
            need(op in (b"R",b"W",b"S") and c not in port and k<len(paths[idx]),"port")
            port.add(c)
            address=int(p[3]);kind,target=paths[idx][k]
            need(address==target and (address>=2048)==bool(stream),"address or isolation")
            if c in held:need(held.pop(c)==(lane,address,cycle),"unstable request")
            if op==b"S":
                held[c]=(lane,address,cycle+1);stall+=1;waits[c]+=1
                continue
            need(kind==op.decode(),"read/write order")
            index=(address ^ ((address>>2) if bank else 0)) & 3
            need(index not in occupied,"bank conflict")
            banks[index]+=1;grants[c]+=1;occupied.add(index)
            record[1]+=1;per_cycle[cycle]+=1
            if op==b"R":
                need(address in known,"uninitialized read")
                if address in last_writer and last_writer[address]!=c:peer+=1
                r+=1
            else:
                value=int(p[4],16)
                need(n==count+1 and value==expected and address not in stores[label],
                     ("wrong output or duplicate",label,address,idx,value,expected))
                w+=1;memory[address]=value;stores[label][address]=value
                known.add(address);last_writer[address]=c
    need(z and host==memory and len(host)==859 and next_id==limits,"incomplete trace")
    need(mac==11868 and dot==10800 and w==len(jobs) and len(stores)==77,"coverage")
    both=len(busy[0]&busy[1])
    need((both==0)==(mode in (0,2)),"arithmetic overlap")
    metrics=dict(cycles=z,first_issue=first,finished=end,
        simultaneous_compute_cycles=both,bf16_active_cycles=len(busy[0]),dot2_active_cycles=len(busy[1]),
        bf16_terms=mac,dot2_terms=dot,peak_occupied_lanes=max_live,peak_compute_cores=max(all_acc.values()),
        four_bank_cycles=sum(n==4 for n in per_cycle.values()),reads=r,stores=w,stalls=stall,
        readback_words=len(host),cross_core_reads=peer,per_core_grants=grants,
        per_core_stalls=waits,per_core_arithmetic=cores,per_bank_grants=banks,
        trace_sha256=digest(raw))
    return metrics,learning(stores,d["initial"])


def device_sources():
    return [*SOURCES,ROOT/"dispatch/m12_dispatch.v"]


def dispatch_gate(folder,sources):
    d=short_program(program.build())
    (folder/"drive.txt").write_bytes(drive(d))
    compile_rtl(folder,0,sources,("CELL_NETLIST","EXTERNAL_RAM","HW_DRIVER"))
    out=simulate(folder,6)
    return check_dispatch_short(out)


def check_dispatch_short(out):
    d=short_program(program.build())
    lines=out.decode("ascii").splitlines()
    need(lines[0].startswith("Z ") and all(x.startswith("H ") for x in lines[1:]),"hardware transaction trace")
    image={cmd>>24 & 4095:v for _,cmd,v,_ in flatten(d)}
    need(len(lines)==len(image)+1,"return count")
    for line,a in zip(lines[1:],sorted(image),strict=True):
        p=line.split()
        need(int(p[1])==a and int(p[2],16)==image[a],"stored word")
    return dict(cycles=int(lines[0].split()[1]),checked_words=len(image),jobs=len(flatten(d)),
        inputs=len(d["initial"]),events_sha256=digest(out), stimulus_sha256=digest(drive(d)))


def configurations():
    for bank in (0,1):
        for mode,policy in enumerate(POLICY):
            yield ("xor" if bank else "low")+"_"+policy,bank,mode,False,0
    for hw in (False,True):
        for v in range(0 if hw else 1,9):
            for m in (2,6):
                label=("hw" if hw else "direct")+str(v)+"_"+("parallel" if m==6 else "serial")
                yield label,0,m,hw,v


def run_campaign(record=False,rtl=False,full=False,provider=None):
    """Check all event archives. Optional hardware execution compares exact bytes."""
    d=program.build()
    points={}
    expected=None
    path=P/"traces"
    if record:path.mkdir(exist_ok=True)
    total=0
    with tempfile.TemporaryDirectory() as name:
        work=Path(name)
        binaries={}
        for label,bank,m,hw,v in configurations():
            test=job_order(d,v)
            archived=path/(label+".txt.gz")
            if provider:
                raw=provider(label,bank,m,hw,v)
            elif not record:
                raw=gzip.decompress(archived.read_bytes())
            if not provider and (full or record or (rtl and (v==0 and (hw or m==6)))):
                key=(hw,bank)
                if key not in binaries:
                    f=work/label
                    f.mkdir()
                    compile_rtl(f,bank,device_sources() if hw else SOURCES,("HW_DRIVER",) if hw else ())
                    binaries[key]=f
                f=binaries[key]
                (f/"drive.txt").write_bytes(drive(test))
                live=simulate(f,m)
                if not record:need(raw==live,label+" replay mismatch")
                raw=live
                total+=1
                print("Live trace",label,flush=True)
            data,outputs=analyze(test,raw,bank,m,hw)
            if expected is None:expected=outputs
            need(outputs==expected,label+" learning or accuracy drift")
            if record:archived.write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
            data["stimulus_sha256"]=digest(drive(test))
            points[label]=data
    pairs=[]
    for hw in ("direct","hw"):
        for i in range(9):
            a,b=(("low_serial_all","low_striped_3_1") if i==0 and hw=="direct" else
                (hw+str(i)+"_serial",hw+str(i)+"_parallel"))
            p,q=points[a],points[b]
            need(p["stimulus_sha256"]==q["stimulus_sha256"],"unequal inputs")
            pairs.append(dict(interface=hw,order=i,serial=p["cycles"],parallel=q["cycles"],
                cycle_saving_pct=round(100*(1-q["cycles"]/p["cycles"]),4),
                speedup_pct=round(100*(p["cycles"]/q["cycles"]-1),4)))
    objects=dict(results=points,pairs=pairs,outputs=expected)
    text=json.dumps(objects,indent=2,sort_keys=True)+"\n"
    if record:(P/"results.json").write_bytes(text.encode())
    else:need((P/"results.json").read_bytes()==text.encode(),"campaign drift")
    print("Validated",len(points),"complete RTL traces and",len(pairs),"matched comparisons,",total,"live runs.")
    return objects


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl",action="store_true",help="Re-simulate both hardware schedules and two direct references")
    parser.add_argument("--full",action="store_true",help="Re-simulate all orders, bank choices and schedules")
    parser.add_argument("--record",action="store_true",help="Replace event files from a full live replay")
    args=parser.parse_args()
    run_campaign(args.record,args.rtl,args.full)
