"""Rebuild the local explorer from checked readbacks and the UCI test rows."""
from pathlib import Path
import gzip, json, sys, struct

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/"inference"))
import infer


def streamed():
    root=BASE/"stream"
    runs=json.loads((root/"results.json").read_bytes())
    fit=json.loads((root/"fit.json").read_bytes())
    def snapshots(name):
        out=[]
        sums={}
        for line in gzip.decompress((root/(name+".txt.gz")).read_bytes()).splitlines():
            item=line.split()
            if item[0]==b"W" and int(item[3])>=3856:
                sums[int(item[3])-3856]=int(item[4],16)
            if item[0]==b"T":
                if set(sums)!=set(range(150)): raise ValueError("partial tile")
                out.append([[sums[i*10+j] for j in range(10)] for i in range(15)])
                sums={}
        return out
    words=snapshots("low")
    if len(words)!=32 or words[-1]!=fit["cpu"]["first_logits"]:raise ValueError("streamed outputs")
    for mode in ("xor","low_burst","xor_burst"):
        if snapshots(mode)!=words:raise ValueError("order changed output")
    def score(bits):
        return struct.unpack("<f",struct.pack("<I",bits))[0] / (1<<20)
    partial=[[[round(score(v),6) for v in sample] for sample in batch] for batch in words]
    return dict(cpu=fit["cpu"]["correct"],runs=runs,scores=partial)


def payload():
    run=json.loads((BASE/"tests/results.json").read_bytes())
    digits=[]
    for i in range(infer.BATCHES):
        z=gzip.decompress((BASE/"tests/traces"/f"digits_{i:02d}.txt.gz").read_bytes())
        out={int(row.split()[1]):int(row.split()[2],16) for row in z.splitlines() if row.startswith(b"H ")}
        for j,(pixels,actual) in enumerate(infer.examples(i)):
            scores=[(out[infer.LOGIT+10*j+k]^0x80000000)-0x80000000 for k in range(10)]
            if scores.index(max(scores))!=run["predictions"][i][j]:raise ValueError("classification")
            digits.append(["".join("0123456789abcdefg"[x] for x in pixels),actual,scores])
    return dict(stream=streamed(),digits=digits,mlp=json.loads((BASE/"tests/large.json").read_bytes()),runs={n:v for n,v in run["runs"].items() if n.startswith("c")},
                train=run["training"],classifier=run["inference"])


def build():
    template=(BASE/"viewer.html.in").read_text(encoding="utf-8")
    return template.replace("@@JSON@@",json.dumps(payload(),separators=(",",":"))).encode()


if __name__=="__main__":
    path=BASE/"Explore-M12-R5.html"
    raw=build()
    if sys.argv[1:]==["--check"]:
        if path.read_bytes()!=raw:raise SystemExit("Viewer mismatch")
    elif not sys.argv[1:]:
        path.write_bytes(raw)
    else: raise SystemExit("Use --check or no argument")
    print("Replay viewer matched",len(raw),"bytes")
