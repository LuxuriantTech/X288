"""Archive check, numerical replay and generic synthesis for one BF16 lane."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import bf16_oracle

ROOT = Path(__file__).resolve().parent
DESIGN = "m12_bf16_mac.v"
BENCH = "tb_bf16.sv"
SYNTH = "read_verilog m12_bf16_mac.v; synth -top m12_bf16_mac -noabc; check -assert; stat"
MUTANTS = {
    "round_half_up":("norm[2] && (norm[3] || (|norm[1:0]))", "norm[2]"),
    "drop_sticky":("aligned[53:28],|aligned[27:0]", "aligned[53:28],1'b0"),
    "ignore_invalid":("if (bad3) begin", "if (1'b0) begin"),
}


def reference():
    data, report = bf16_oracle.vectors()
    report["source_sha256_lf"] = {
        f:sha256((ROOT/f).read_text(encoding="ascii").encode("ascii")).hexdigest()
        for f in (DESIGN,BENCH,"bf16_oracle.py","verify.py","audit.py")}
    report["vectors_sha256"] = sha256(data).hexdigest()
    return data, report


def check(report, ref, synth=True):
    if not __debug__:
        raise RuntimeError("Run without -O so validation checks remain enabled")
    assert all(report[k] == value for k,value in ref.items())
    assert report["pass_log"] == "PASS cycles=%d checked=%d" % (ref["cycles"],ref["checked"])
    assert report["mutations_rejected"] == list(MUTANTS)
    assert ref["reset_cancelled"] == 3 and ref["inputs"]["cancellation"] == 128*128
    assert set(ref["flag_histogram"]) == {"0","1","3","5","8"}
    if synth:
        mapped = report["synthesis"]
        assert mapped["structural_problems"] == 0 and mapped["command"] == SYNTH
        assert mapped["primitives"] and sum(mapped["primitives"].values()) == mapped["generic_cells"]
        assert all(k.startswith("$_") and "LATCH" not in k for k in mapped["primitives"])


def run(work, cmd, negative=False):
    p = subprocess.run(cmd,cwd=work,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       text=True,timeout=120)
    if negative:
        if p.returncode==0 or "FATAL:" not in p.stdout or "arithmetic mismatch" not in p.stdout:
            raise RuntimeError("Negative control failed\n"+p.stdout[-800:])
    elif p.returncode:
        raise RuntimeError(p.stdout[-800:])
    return p.stdout


def sim(work, name, negative=False):
    run(work,["iverilog","-g2012","-Wall","-o","sim.vvp","-s","tb_bf16",name,BENCH])
    return run(work,["vvp","sim.vvp"],negative)


def synthesize(work):
    if shutil.which("yosys"):
        tool = ["yosys"]
    elif importlib.util.find_spec("yowasp_yosys"):
        tool = [sys.executable,"-B","-c",
                "import sys,yowasp_yosys as y;sys.exit(y.run_yosys(sys.argv[1:]))"]
    else:
        tool = ["yowasp-yosys"]
    log = run(work,tool+["-p",SYNTH])
    (work/"synthesis.log").write_text(log,encoding="utf-8")
    if "Found and reported 0 problems" not in log:
        raise RuntimeError("Synthesis did not confirm structural checks")
    section = log.split("=== m12_bf16_mac ===")[-1]
    primitives = {name:int(n) for n,name in re.findall(r"^\s*(\d+)\s+(\$_\S+)",section,re.M)}
    print("PASS generic primitives",sum(primitives.values()),flush=True)
    return dict(version=run(work,tool+["-V"]).split(" (")[0],command=SYNTH,structural_problems=0,
                primitives=primitives,generic_cells=sum(primitives.values()))


def verify(work, synth):
    work.mkdir(parents=True,exist_ok=True)
    for name in (DESIGN,BENCH):
        shutil.copyfile(ROOT/name,work/name)
    data, ref = reference()
    (work/"vectors.txt").write_bytes(data)
    log = sim(work,DESIGN)
    if not log.startswith("PASS ") or "ERROR:" in log:
        raise RuntimeError(log[-800:])
    print(log.splitlines()[0],flush=True)
    report = dict(ref,pass_log=log.splitlines()[0],mutations_rejected=[],
                  iverilog=run(work,["iverilog","-V"]).splitlines()[0])
    source = (ROOT/DESIGN).read_text(encoding="ascii")
    for name,(before,after) in MUTANTS.items():
        assert source.count(before)==1
        (work/"mutant.v").write_text(source.replace(before,after),encoding="ascii")
        sim(work,"mutant.v",True)
        report["mutations_rejected"].append(name)
        print("REJECT",name,flush=True)
    if synth:
        report["synthesis"] = synthesize(work)
    check(report,ref,synth)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synth",action="store_true")
    parser.add_argument("--work",type=Path,help="dedicated scratch directory, files overwritten")
    parser.add_argument("--output",type=Path,help="new JSON report")
    args = parser.parse_args()
    if args.work:
        report = verify(args.work.resolve(),args.synth)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            report = verify(Path(tmp),args.synth)
    if args.output:
        args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode("ascii"))
