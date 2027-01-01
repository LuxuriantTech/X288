"""Replay a larger standalone training job using the whole resident memory."""
from pathlib import Path
import argparse, gzip, json, sys, tempfile
import campaign as c

P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/"network"))
import mlp


def evaluate(cores,live=False,generate=False,xor=0):
    workload=mlp.build()
    workload["infer"]=[]
    text=c.drive(workload)
    fname=P/"traces"/("mlp_"+str(cores)+("_xor" if xor else "")+".txt.gz")
    if live or generate:
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)
            c.compile_rtl(out,xor,cores)
            (out/"drive.txt").write_bytes(text)
            raw=c.simulate(out,2)
            if not generate:c.need(raw==gzip.decompress(fname.read_bytes()),"MLP trace drift")
    else:
        raw=gzip.decompress(fname.read_bytes())
    summary,stores=c.analyze(workload,raw,xor,2,cores)
    score=mlp.score(stores)
    summary.update(stimulus_sha256=c.digest(text),initial_words=len(workload["initial"]))
    if generate:fname.write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
    print("MLP",cores,"cores",summary["stores"],"stores",summary["cycles"],"cycles",flush=True)
    return dict(result=score,run=summary,cpu_full_test=mlp.full_test(stores) if cores==8 and not xor else None)


def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--full",action="store_true")
    arg.add_argument("--record",choices=(4,8),type=int)
    arg.add_argument("--summarize",action="store_true")
    arg.add_argument("--xor",action="store_true",help="With --record, use XOR mapping")
    args=arg.parse_args()
    if args.record:
        evaluate(args.record,generate=True,xor=int(args.xor))
        return
    a,b=[evaluate(n,live=args.full) for n in (4,8)]
    c.need(a["result"]==b["result"] and a["run"]["stimulus_sha256"]==b["run"]["stimulus_sha256"],"paired MLP")
    data=dict(result=a["result"],c4=a["run"],c8=b["run"],cpu_full_test=b["cpu_full_test"])
    for n in (4,8):
        other=evaluate(n,live=args.full,xor=1)
        c.need(other["result"]==data["result"] and other["run"]["stimulus_sha256"]==data["c8"]["stimulus_sha256"],
               "address mapping changed the workload or result")
        data["c"+str(n)+"_xor"]=other["run"]
    reference=json.loads((P.parent/"network/results.json").read_bytes())
    c.need(data["result"]==reference["training"] and data["cpu_full_test"]==reference["full_test"],
           "captured weights disagree with the independent reference")
    raw=(json.dumps(data,sort_keys=True,indent=2)+"\n").encode()
    file=P/"large.json"
    if args.summarize:file.write_bytes(raw)
    else:c.need(file.read_bytes()==raw,"large summary drift")


if __name__=="__main__":main()
