"""Concurrent and serial replay. The HDL sees descriptors, no reference answers."""
from pathlib import Path
import collections, gzip, hashlib, json, os, shutil, struct, subprocess, sys, tempfile
ROOT=Path(__file__).resolve().parents[1]
P=ROOT/"tests"
sys.path[:0]=[str(ROOT/"training"),str(ROOT/"inference")]
import train, infer
SOURCES=sorted((ROOT/"rtl").glob("*.v"))+[ROOT/"memory/m12_sram.v"]+sorted((ROOT/"memory/models").glob("*.v"))


def program(batch=0,train_enabled=True):
    a=train.build() if train_enabled else {"initial":{},"train":[]}
    b=infer.build(batch)
    assert not a["initial"].keys() & b["initial"].keys()
    return dict(initial={**a["initial"],**b["initial"]},train=a["train"],infer=b["infer"],batch=batch)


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


def compile_rtl(folder,bank=0,cores=8,sources=None,defines=("FUNCTIONAL",)):
    if sources is None:sources=SOURCES
    subprocess.run(["iverilog","-g2012","-s","tb_run","-P",f"tb_run.HASH={bank}","-P",f"tb_run.CORES={cores}",
                    *["-D"+x for x in defines],"-o","sim.vvp",*sources,P/"tb_run.sv"],
                   cwd=folder,check=True,timeout=120)


def simulate(folder,mode):
    f=folder/"trace.txt"
    result=subprocess.run(["vvp","sim.vvp","+MODE="+str(mode)],cwd=folder,
                          check=True,timeout=720,stdout=subprocess.PIPE,text=True)
    need("PASS cycles=" in result.stdout,"incomplete simulation")
    return f.read_bytes().replace(b"\r\n",b"\n")


def accesses(cmd):
    a,b,d,g=(cmd>>s & 4095 for s in (0,12,24,36))
    n,da,db,f=(cmd>>s & 255 for s in (48,56,64,72))
    return ([("R",d)] if f & 2 else [])+[
        entry for k in range(n) for entry in (("R",a+k*da),("R",b+k*db))
        ]+([("R",g)] if f & 16 else [])+[("W",d)]


def digest(x):
    return hashlib.sha256(x).hexdigest()


def analyze(d,raw,bank,mode,cores):
    """Check a live or archived event stream independently of the SV driver."""
    jobs=flatten(d)
    need(0<len(jobs)<=32768,"unexpected workload")
    cut=sum(len(s["jobs"]) for s in d["train"])
    resident_train_only=bool(cut) and cut==len(jobs)
    command=[cmd for _,cmd,_,_ in jobs]
    paths=[accesses(x) for x in command]
    live={}; stage=[None,None]; active=[0,0]; first=[None,None]; end=[0,0]
    next_id=[0,cut]; limits=[cut,len(jobs)]; closed=[False,False]
    held={}; stores=collections.defaultdict(dict); last_writer={}
    previous=-1; memory={}; known=set(d["initial"]); host={}
    r=w=stall=peer=mac=dot=0
    busy=[set(),set()]
    counts=[0]*cores; grants=[0]*cores; waits=[0]*cores
    banks=[0]*8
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
        need(0<=lane<4*cores,"lane")
        if cycle!=previous:
            issue.clear();port.clear();occupied.clear();commands.clear()
            previous=cycle
        if op==b"C":
            idx=int(p[3]);stream=int(idx>=cut)
            need(lane not in live and lane not in commands and idx==next_id[stream] and idx<limits[stream],"launch")
            if mode==2 or not cut:need(not active[1-stream] and (stream==0 or next_id[0]==cut),"serial overlap")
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
                counts[c]+=1
                mac+=int(code==1)
                dot+=int(code==2)
                all_acc[cycle]+=1
        else:
            need(op in (b"R",b"W",b"S") and c not in port and k<len(paths[idx]),"port")
            port.add(c)
            address=int(p[3]);kind,target=paths[idx][k]
            need(address==target and (resident_train_only or (address>=2048)==bool(stream)),"address or isolation")
            if c in held:need(held.pop(c)==(lane,address,cycle),"unstable request")
            if op==b"S":
                held[c]=(lane,address,cycle+1);stall+=1;waits[c]+=1
                continue
            need(kind==op.decode(),"read/write order")
            index=(address ^ ((address>>3) if bank else 0)) & 7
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
    need(z and host==memory and len(host)==len(set(cmd>>24&4095 for cmd in command)) and next_id==limits,"incomplete trace")
    need(w==len(jobs) and len(stores)==len(d["train"])+len(d["infer"]),"coverage")
    if resident_train_only:
        need(mac==sum((c>>48)&255 for c in command) and dot==0 and mode==2,"standalone arithmetic")
    else:
        need(mac==(58184 if cut else 0) and dot==33*(len(jobs)-cut),"paired arithmetic")
    both=len(busy[0]&busy[1])
    need((both==0)==(mode==2 or not cut),"arithmetic overlap")
    metrics=dict(cycles=z,first_issue=first,finished=end,
        simultaneous_compute_cycles=both,bf16_active_cycles=len(busy[0]),dot2_active_cycles=len(busy[1]),
        bf16_terms=mac,dot2_terms=dot,peak_occupied_lanes=max_live,peak_compute_cores=max(all_acc.values()),
        eight_bank_cycles=sum(n==8 for n in per_cycle.values()),reads=r,stores=w,stalls=stall,
        readback_words=len(host),cross_core_reads=peer,per_core_grants=grants,
        per_core_stalls=waits,per_core_arithmetic=counts,per_bank_grants=banks,
        trace_sha256=digest(raw))
    return metrics,stores


def schedules():
    for chips in (4,8):
        for bank,b in enumerate(("low","xor")):
            for mode,name in ((2,"serial"),(6,"parallel")):
                yield f"c{chips}_{b}_{name}",chips,bank,mode,None
    for i in range(infer.BATCHES):
        yield f"digits_{i:02d}",8,0,6,i


def record(live=False,full=False,write=False):
    runs={}
    aggregate=dict(samples=0,correct=0,cycles=0,terms=0,descriptors=0,ties=0,
                   confusion=[[0]*10 for _ in range(10)])
    scores=bytearray()
    progs=program()
    pair=training=None
    tag=None
    checked=0
    batch_outputs=[]
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        bins={}
        for name,cores,bank,mode,i in schedules():
            d=progs if i is None else program(i,False)
            stimulus=drive(d)
            path=P/"traces"/(name+".txt.gz")
            raw=gzip.decompress(path.read_bytes())
            if full or (live and name in ("c8_low_parallel","c4_xor_serial","digits_49")):
                key=cores,bank
                if key not in bins:
                    folder=tmp/f"run{cores}_{bank}"
                    folder.mkdir()
                    compile_rtl(folder,bank,cores)
                    bins[key]=folder
                folder=bins[key]
                (folder/"drive.txt").write_bytes(stimulus)
                observed=simulate(folder,mode)
                need(observed==raw,"Icarus mismatch "+name)
                checked+=1
                print("Live simulation",name,flush=True)
            metrics,stores=analyze(d,raw,bank,mode,cores)
            metrics.update(stimulus_sha256=digest(stimulus),initial_words=len(d["initial"]))
            runs[name]=metrics
            result=infer.score(stores,d["batch"])
            if i is None:
                learn=train.score(stores)
                if pair is None:
                    pair,training,tag=result,learn,metrics["stimulus_sha256"]
                need((pair,training,tag)==(result,learn,metrics["stimulus_sha256"]),"model or stimulus changed")
                need(metrics["peak_occupied_lanes"]==cores*4 and
                     all(metrics["per_core_arithmetic"]),"unused context or processor")
            else:
                if i==0:need(result==pair,"first batch vs concurrent")
                batch_outputs.append(result["predictions"])
                for key in ("samples","correct","ties"):aggregate[key]+=result[key]
                aggregate["cycles"]+=metrics["cycles"]
                aggregate["terms"]+=metrics["dot2_terms"]
                aggregate["descriptors"]+=metrics["stores"]
                for j,row in enumerate(result["confusion"]):
                    for k,n in enumerate(row):aggregate["confusion"][j][k]+=n
                for _,v in sorted(stores[f"digits_{i:03d}"].items()):
                    scores.extend(v.to_bytes(4,"little"))
    aggregate.update(stores_le32_sha256=digest(scores),accuracy=aggregate["correct"]/aggregate["samples"])
    cpu=json.loads((ROOT/"inference/results.json").read_bytes())["inference"]
    need(all(cpu[k]==v for k,v in aggregate.items() if k!="cycles"),"complete classifier differs from the CPU")
    need(training==json.loads((ROOT/"training/results.json").read_bytes())["training"]["bf16"],"training differs from the CPU")
    data=dict(runs=runs,training=training,combined_inference=pair,inference=aggregate,predictions=batch_outputs)
    encoded=(json.dumps(data,indent=2,sort_keys=True)+"\n").encode()
    file=P/"results.json"
    if write:file.write_bytes(encoded)
    else:need(file.read_bytes()==encoded,"summary drift")
    print("Validated",len(runs),"complete traces and",checked,"live runs.")
    print("UCI",aggregate["correct"],"/",aggregate["samples"],"cycles",aggregate["cycles"])
    return data


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl",action="store_true",help="Re-simulate three selected workloads")
    parser.add_argument("--full",action="store_true",help="Re-simulate all 58 workloads")
    parser.add_argument("--summarize",action="store_true",help="Update the summary from the archived traces")
    args=parser.parse_args()
    record(args.rtl,args.full,args.summarize)
