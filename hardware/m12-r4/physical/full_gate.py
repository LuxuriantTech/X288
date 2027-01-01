"""Run a complete two-stream test on mapped cells and four synchronous RAM models."""
from pathlib import Path
import gzip,sys,subprocess as sp,hashlib,shutil,json
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P.parent/"tests"))
import campaign as c


def expected(case):
    trace=gzip.decompress((c.P/"traces"/f"hw0_{case}.txt.gz").read_bytes())
    return b"".join(x for x in trace.splitlines(keepends=True) if x.startswith((b"Z ",b"H ")))


def run(w,case):
    w.mkdir(parents=True,exist_ok=False)
    s=P/"dispatch"
    with gzip.open(s/"routed.v.gz","rb") as f:
        cells=f.read()
    c.need(c.digest(cells)==json.loads((s/"identity.json").read_bytes())["routed.v"],"netlist")
    (w/"routed.v").write_bytes(cells)
    (w/"drive.txt").write_bytes(c.drive(c.program.build()))
    with (w/"library.log").open("wb") as fd:
        sp.run(["yosys","-p","read_liberty -ignore_miss_func ../cells.lib; write_verilog -noattr cells.v"],
               cwd=w,stdout=fd,stderr=sp.STDOUT,check=True)
    c.compile_rtl(w,0,[w/"cells.v",w/"routed.v"],("CELL_NETLIST","EXTERNAL_RAM","HW_DRIVER"))
    m=2 if case=="serial" else 6
    sp.run(["vvp","sim.vvp",f"+MODE={m}"],cwd=w,check=True,timeout=1800)
    data=(w/"trace.txt").read_bytes().replace(b"\r\n",b"\n")
    c.need(data==expected(case),"cell result differs")
    print(case,"mapped cells",len(data.splitlines())-1,"words",data.splitlines()[0].decode(),c.digest(data))
    return data


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[2] in ("serial","parallel"):
        run(Path(sys.argv[1]).resolve(),sys.argv[2])
    elif len(sys.argv)==1:
        for case in ("serial","parallel"):
            c.need((P/"dispatch"/("full_"+case+".txt")).read_bytes()==expected(case),"archived full gate trace")
        print("Full mapped traces agree with both served workloads and cycle counts.")
    else:raise SystemExit("Pass a fresh output directory and serial or parallel")
