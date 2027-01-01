"""Run from any directory. Requires Icarus and optionally Yosys."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import oracle

ROOT = Path(__file__).resolve().parent
RTL = ("m12_map.sv", "m12_fabric.sv", "m12_gemv.sv")
BENCH = ("tb_fabric.sv", "tb_gemv.sv")
SEED = 28812


def run(cmd, work):
    result = subprocess.run(cmd, cwd=work, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stdout[-2500:])
    return result.stdout


def sim(top, work, *args):
    log = run(["vvp", top + ".vvp", *args], work)
    if not log.startswith("PASS ") or "ERROR:" in log:
        raise RuntimeError(log[-1000:])
    print(log.splitlines()[0], flush=True)
    return {k:int(v) for k,v in re.findall(r"(\w+)=(\d+)", log.splitlines()[0])}


def synthesize(work):
    if shutil.which("yosys"):
        tool = ["yosys"]
    elif importlib.util.find_spec("yowasp_yosys"):
        tool = [sys.executable, "-B", "-c",
                "import sys,yowasp_yosys as y;sys.exit(y.run_yosys(sys.argv[1:]))"]
    else:
        tool = ["yowasp-yosys"]
    report = {"version":run(tool + ["-V"], work).split(" (")[0]}
    for top in ("m12_fabric","m12_gemv"):
        cmd = "read_verilog -sv " + " ".join(RTL) + "; "
        cmd += "synth -flatten -noabc -top " + top + "; check -assert; stat"
        log = run(tool + ["-p", cmd], work)
        (work / (top + ".log")).write_text(log, encoding="utf-8")
        section = log.split("=== " + top + " ===")[-1]
        cells = {kind:int(n) for n,kind in re.findall(r"^\s*(\d+)\s+(\$_\S+)",section,re.M)}
        if not cells or "Found and reported 0 problems" not in log or "$_DLATCH" in section:
            raise RuntimeError(section[-1200:])
        report[top] = dict(generic_cells=sum(cells.values()), by_type=cells, command=cmd)
        print(top, sum(cells.values()), "generic primitives", flush=True)
    return report


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(work, synth):
    if not __debug__:
        raise RuntimeError("Run without -O so oracle checks remain enabled")
    work.mkdir(parents=True, exist_ok=True)
    for name in RTL + BENCH:
        shutil.copyfile(ROOT / name, work / name)
    report = dict(seed=SEED, capacity_bytes=oracle.CAP, bank_bytes=oracle.BANK,
                  tail_start=oracle.START, tail_bytes_per_quadrant=oracle.TAIL,
                  iverilog=run(["iverilog","-V"],work).splitlines()[0],
                  source_sha256={name:digest(ROOT/name)
                                 for name in (*RTL,*BENCH,"verify.py","oracle.py")})
    count = oracle.mappings(work, SEED)
    trace = oracle.trace(work, SEED)
    workload = oracle.workload(work, SEED)
    for top in ("tb_fabric","tb_gemv"):
        run(["iverilog","-g2012","-Wall","-s",top,"-o",top+".vvp",*RTL,top+".sv"],work)
    assert sim("tb_fabric",work) == dict(mappings=count,cycles=trace["cycles"])
    report.update(mapping_probes=count, fabric=trace, gemv=workload)
    modes = {}
    for mode, name in enumerate(("parallel","serialized","shared_vector","faults")):
        row = sim("tb_gemv",work,"+mode=" + str(mode))
        assert row.pop("mode") == mode and row["rows"] == workload["rows"]
        if mode < 3:
            assert row["reads"] == workload["reads"] and row["writes"] == workload["writes"]
            assert row["peak"] == (1 if mode == 1 else 4)
        modes[name] = row
    workload["modes"] = modes
    assert modes["parallel"]["cycles"] < modes["shared_vector"]["cycles"] < modes["serialized"]["cycles"]
    workload["serialized_over_parallel_cycles"] = round(
        modes["serialized"]["cycles"] / modes["parallel"]["cycles"], 6)
    report["vector_sha256"] = {name:digest(work/name)
                               for name in ("map.txt","trace.txt","ram.txt","cmd.txt")}
    if synth:
        report["synthesis"] = synthesize(work)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synth",action="store_true",help="also run generic synthesis")
    parser.add_argument("--work",type=Path,help="dedicated scratch directory, files overwritten")
    parser.add_argument("--output",type=Path,help="write JSON evidence")
    args = parser.parse_args()
    if args.work:
        report = verify(args.work.resolve(), args.synth)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            report = verify(Path(tmp), args.synth)
    if args.output:
        args.output.write_bytes((json.dumps(report,indent=2)+"\n").encode("ascii"))
