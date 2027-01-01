"""Build the standalone review from the command traces and classifier stores."""
from pathlib import Path
import gzip,json,sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"workload"))
import program

def load(p):
    return json.loads((ROOT/p).read_bytes())


def lines(name):
    return gzip.decompress((ROOT/"tests/traces"/(name+".txt.gz")).read_bytes()).splitlines()


def sample(name,d):
    row=d["results"][name]
    n=row["cycles"]
    bins=[[0,0,0] for _ in range(160)]
    last=-1
    mask=0
    for line in lines(name):
        if line.startswith(b"A ") and not line.endswith(b" 0"):
            _,t,_,op=line.split()
            t,op=int(t),int(op)
            cell=bins[t*160//n]
            cell[op-1]+=1
            if last!=t:last=t;mask=0
            if mask!=3 and mask|op==3:cell[2]+=1
            mask|=op
    assert sum(x[2] for x in bins)==row["simultaneous_compute_cycles"]
    return dict(cycles=n,finished=row["finished"],stalls=row["stalls"],
                cross=row["cross_core_reads"],overlap=row["simultaneous_compute_cycles"],bins=bins)


def glyphs():
    logits={}
    for line in lines("hw0_parallel"):
        if line.startswith(b"W "):
            _,_,_,addr,data=line.split()
            logits[int(addr)]=(int(data,16)^0x80000000)-0x80000000
    return [[pixels,target,[logits[a] for a in row]] for (pixels,target),row in
            zip(program.digits()[1],program.trace_map()["infer"]["logits"],strict=True)]


def payload():
    records=load("tests/results.json")
    pairs={}
    for item in records["pairs"]:
        key=item["interface"]+str(item["order"])
        a,b=("low_serial_all","low_striped_3_1") if key=="direct0" else (key+"_serial",key+"_parallel")
        pairs[key]=[sample(k,records) for k in (a,b)]
    return dict(pairs=pairs,training=records["outputs"]["training"],digits=glyphs())


def build():
    return (ROOT/"viewer.html.in").read_text(encoding="utf-8").replace(
        "@@INPUT@@",json.dumps(payload(),separators=(",",":"))).encode()


if __name__=="__main__":
    path=ROOT/"Explore-M12-R4.html"
    raw=build()
    if sys.argv[1:]==["--check"]:
        if path.read_bytes()!=raw:raise SystemExit("HTML report drift")
    elif not sys.argv[1:]:
        path.write_bytes(raw)
    else:raise SystemExit("use --check to verify")
    print("RTL viewer verified",len(raw),"bytes")
