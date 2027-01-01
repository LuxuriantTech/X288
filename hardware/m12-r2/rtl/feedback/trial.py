"""Trace independent recurrences, then compare every cycle with the RTL."""
import argparse, json, random, subprocess, sys, tempfile
from pathlib import Path
P=Path(__file__).resolve().parent
BF=P.parent/"bf16"
sys.path.insert(0,str(BF))
from bf16_oracle import exact


def vectors():
    text=[]
    stats={}
    rng=random.Random(2880404)
    due={}
    state=[0]*4
    next_at=[0]*4
    dropped=completed=0

    def step(tag=0,a=0,b=0,valid=False,reset=False):
        nonlocal dropped,completed
        t=len(text)
        if reset:
            dropped+=len(due)
            due.clear()
            state[:]=next_at[:]=[0]*4
        ready=not reset and t>=next_at[tag]
        if ready and valid:
            state[tag],flags=exact(a,b,state[tag])
            due[t+3]=(tag,state[tag],flags)
            next_at[tag]=t+4
        output=due.pop(t,None)
        completed+=int(output is not None)
        v=(reset,valid,tag,a,b,ready,output is not None,*(output or (0,0,0)))
        text.append(" ".join(f"{n:x}" for n in v)+"\n")
        return ready

    for streams in (1,2,3,4):
        step(reset=True)
        start=len(text)
        i=0
        while len(text)<start+1024:
            i+=int(step(i%streams,0x3f80,0x3f80,True))
        assert i==256*streams
        stats[str(streams)]=dict(issue_cycles=1024,operations=i)
        for _ in range(4):step()
    # Explicit reset just before three different results would retire.
    for j in range(3):step(j,0x4000,0x3f80,True)
    step(reset=True)
    specials=(0,0x8000,1,0x7f80,0x7f7f,0x0080,0x8080,0x4000,0xbf80)
    for i in range(4096):
        def operand():
            return rng.choice(specials) if i%7==0 else rng.randrange(65536)
        tag,a,b=rng.randrange(4),operand(),operand()
        if i%9==0:step()
        while not step(tag,a,b,True):
            pass
    for _ in range(4):step()
    assert not due and dropped==3 and completed==6656
    return "".join(text),dict(streams=stats,cycles=len(text),checked=completed,flushed=dropped)


def verify(mapped=None,negative=False):
    data,report=vectors()
    with tempfile.TemporaryDirectory() as td:
        w=Path(td)
        (w/"feedback.txt").write_bytes(data.encode())
        def simulate(files,inject=False):
            subprocess.run(["iverilog","-g2012","-s","tb_feedback","-o","sim.vvp",*files,
                            P/"tb_feedback.sv"],cwd=w,check=True)
            out=subprocess.run(["vvp","sim.vvp"],cwd=w,capture_output=True,text=True,timeout=45)
            expected="PASS cycles={cycles} checked={checked}".format(**report)
            if inject:
                if not out.returncode or "feedback at" not in out.stdout:
                    raise RuntimeError("missed forwarding fault")
            elif out.returncode or expected not in out.stdout.splitlines():
                raise RuntimeError(out.stdout+out.stderr)
            if mapped:
                (mapped/"gate.log").write_text(out.stdout)
        if mapped:
            simulate([mapped/"cells.v",mapped/"routed.v"])
        else:
            lane=BF/"m12_bf16_mac.v"
            simulate([lane,P/"m12_feedback.v"])
            if negative:
                bad=(P/"m12_feedback.v").read_text().replace("bypass ? result :","1'b0 ? result :")
                (w/"bad.v").write_text(bad)
                simulate([lane,w/"bad.v"],True)
    print("Feedback simulation passed",report)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--rtl",action="store_true")
    p.add_argument("--layout",type=Path)
    p.add_argument("--write",action="store_true")
    opt=p.parse_args()
    saved=P/"results.json"
    _,result=vectors()
    if opt.rtl:verify(negative=True)
    if opt.layout:verify(opt.layout.resolve())
    if opt.write:
        if not opt.rtl:raise ValueError("use --rtl to update")
        saved.write_bytes((json.dumps(result,indent=2)+"\n").encode())
    if json.loads(saved.read_bytes())!=result:raise ValueError("feedback results changed")
