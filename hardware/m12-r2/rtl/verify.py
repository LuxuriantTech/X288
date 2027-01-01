"""Compile and run the chiplet, deliberately broken variants, and optional synthesis."""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
import audit
import oracle

ROOT = Path(__file__).resolve().parent
DESIGN = "m12_chiplet.v"
BENCH = "tb_chiplet.sv"
SYNTH = ("read_verilog m12_chiplet.v; synth -top m12_chiplet -noabc; "
         "check -assert; tee -o stat.json stat -json")


def run(work, cmd, expect_failure=None):
    p = subprocess.run(cmd, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, timeout=180)
    if expect_failure is not None:
        if p.returncode == 0 or expect_failure not in p.stdout or "FATAL:" not in p.stdout:
            raise RuntimeError("Mutation escaped detection or failed unexpectedly\n"+p.stdout[-800:])
    elif p.returncode:
        raise RuntimeError(p.stdout[-1600:])
    return p.stdout


def synthesize(work):
    if shutil.which("yosys"):
        tool = ["yosys"]
    elif importlib.util.find_spec("yowasp_yosys"):
        tool = [sys.executable, "-B", "-c",
                "import sys,yowasp_yosys as y;sys.exit(y.run_yosys(sys.argv[1:]))"]
    else:
        tool = ["yowasp-yosys"]
    log = run(work, tool + ["-p",SYNTH])
    (work/"synthesis.log").write_text(log, encoding="utf-8")
    if "Found and reported 0 problems" not in log:
        raise RuntimeError("No successful structural check reported")
    stats = json.loads((work/"stat.json").read_text(encoding="utf-8"))
    cells = {key.lstrip("\\"):row["num_cells_by_type"] for key,row in stats["modules"].items()}
    top = cells["m12_chiplet"]
    instances = {k:v for k,v in top.items() if not k.startswith("$")}
    size = {name:sum(v for k,v in types.items() if k.startswith("$_")) for name,types in cells.items()}
    flat = stats["design"]["num_cells_by_type"]
    primitives = {k:v for k,v in flat.items() if k.startswith("$_")}
    print("PASS generic synthesis",instances,sum(primitives.values()),flush=True)
    return dict(command=SYNTH, version=stats["creator"].split(" (")[0], instances=instances,
                structural_problems=0, primitives=primitives, generic_cells=sum(primitives.values()),
                local_primitives=size)


def simulate(work, source, failure=None):
    run(work, ["iverilog","-g2012","-Wall","-s","tb_chiplet","-o","sim.vvp",source,BENCH])
    return run(work, ["vvp","sim.vvp"], failure)


def mutations(work, vectors):
    changes = {
        "subtract":("acc <= acc + xy;", "acc <= acc - xy;", 1),
        "bad_request_parity":("assign req_parity = ^", "assign req_parity = ~^", 0),
        "ignore_reply_parity":("assign fault = rsp_error ||", "assign fault = rsp_error || 1'b0 &&", 6),
    }
    good = (ROOT/DESIGN).read_text(encoding="ascii")
    rejected = {}
    lines = vectors.splitlines(keepends=True)
    headers = [i for i,line in enumerate(lines) if b" " in line] + [len(lines)]
    assert len(headers) == len(oracle.CASES)+1
    try:
        for name,(before,after,case) in changes.items():
            assert good.count(before) == 1
            (work/"mutant.v").write_text(good.replace(before,after), encoding="ascii")
            (work/"cases.txt").write_bytes(b"".join(lines[headers[case]:headers[case+1]]))
            reason = audit.MUTANTS[name]
            simulate(work, "mutant.v", reason)
            rejected[name] = reason
            print("REJECT",name,reason,flush=True)
    finally:
        (work/"cases.txt").write_bytes(vectors)
    return rejected


def verify(work, synth):
    work.mkdir(parents=True,exist_ok=True)
    for source in (DESIGN,BENCH):
        shutil.copyfile(ROOT/source,work/source)
    vectors, cpu = oracle.generate()
    (work/"cases.txt").write_bytes(vectors)
    log = simulate(work,DESIGN)
    if "ERROR:" in log or "FATAL:" in log:
        raise RuntimeError(log[-800:])
    passed = [line for line in log.splitlines() if line.startswith("PASS ")]
    if len(passed) != len(cpu):
        raise RuntimeError(log[-800:])
    print("\n".join(passed),flush=True)
    simulation = {name:audit.parse_pass(line) for name,line in zip(cpu,passed)}
    report = dict(cores=64,groups=3,capacity_bytes=oracle.CAP,group_bytes=oracle.CAP//3,
                  seed=oracle.SEED,source_sha256_lf=audit.hashes(),
                  stimulus_sha256=sha256(vectors).hexdigest(),
                  iverilog=run(work,["iverilog","-V"]).splitlines()[0],
                  cpu=cpu,simulation=simulation,pass_log=passed,
                  mutations_rejected=mutations(work,vectors))
    if synth:
        report["synthesis"] = synthesize(work)
    audit.check(report,synth)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synth",action="store_true")
    parser.add_argument("--work",type=Path,help="dedicated scratch directory, files overwritten")
    parser.add_argument("--output",type=Path,help="new JSON report")
    args = parser.parse_args()
    if args.work:
        result = verify(args.work.resolve(),args.synth)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            result = verify(Path(tmp),args.synth)
    if args.output:
        args.output.write_bytes((json.dumps(result,indent=2)+"\n").encode("ascii"))
