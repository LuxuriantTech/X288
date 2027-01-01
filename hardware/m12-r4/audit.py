"""Verify the standalone X288 M12 R4 archive. No network access."""
import argparse,hashlib,json,sys,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent


def need(test,why):
    if not test:raise ValueError(why)


def read(name):
    return json.loads((ROOT/name).read_bytes())


def manifest():
    rows=[]
    for f in ROOT.rglob("*"):
        if (not f.is_file() or f==ROOT/"SHA256SUMS" or
                "__pycache__" in f.parts or f.suffix in (".pyc",".pyo")):continue
        need(not f.is_symlink(),"unexpected symlink")
        with f.open("rb") as stream:
            rows.append((f.relative_to(ROOT).as_posix(),hashlib.file_digest(stream,"sha256").hexdigest()))
    return "".join(f"{h}  {name}\n" for name,h in sorted(rows)).encode()


def run(part,*args):
    print("Checking",part,*args,flush=True)
    subprocess.run([sys.executable,"-B","-S",ROOT/part,*args],cwd=ROOT,check=True)


def crosscheck():
    data=read("tests/results.json")
    out=data["outputs"]
    src=read("workload/results.json")
    need(len(data["results"])==50 and len(data["pairs"])==18,"run coverage")
    for item,record in zip(out["training"],src["training"]["curve"],strict=True):
        need(item["step"]==record["step"] and item["loss"]==record["bf16"]["loss"] and
             item["correct"]==record["bf16"]["correct"],"device vs CPU learning curve")
    need(out["inference_correct"]==src["inference"]["correct"] and out["parameters_updated"]==25,"quality")
    need([(x["sample"],x["target"],x["predicted"]) for x in out["errors"]]==
         [(x["sample"],x["target"],x["prediction"]) for x in src["inference"]["errors"]],"classification errors")
    trials=read("physical/trials.json")
    physical=read("physical/results.json")
    for target,base in (("cluster","array4"),("dispatch","array6")):
        d=physical[target]
        for field,key in (("before_repair",base),("extracted",base+"fix")):
            t=trials[key]
            for mode in ("setup","hold"):
                need(t["slack_ps"][mode]==[d[field][k][mode+"_ps"] for k in ("0","1","3","5")],"timing ledger")
        need(d["marker_history"]==trials[base+"fix"]["route_markers"],"router ledger")
        need(d["nominal_screen"] and d["skipped_layers"]==["V"+str(i) for i in range(1,9)],"screen scope")
    shifted=read("physical/dispatch/periods_5.json")
    need([r["period_ps"] for r in shifted]==[2850,2550,2500],"shifted clock sweep")
    base=physical["dispatch"]["extracted"]["5"]
    for row in shifted:
        need(abs(row["setup_ps"]-(base["setup_ps"]+row["period_ps"]-2850))<.003 and
             base["hold_ps"]==row["hold_ps"] and row["hold_failures"]==0 and
             (row["setup_ps"]<0)==(row["setup_failures"]>0),"shifted slacks")


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--rtl",action="store_true",help="Icarus component tests, negative controls and four full workloads")
    a.add_argument("--full",action="store_true",help="Include every live RTL schedule and permutation")
    a.add_argument("--synth",action="store_true",help="Use Yosys and Icarus to verify the optimized circuit")
    args=a.parse_args()
    need(__debug__ and sys.version_info>=(3,11),"Use Python >=3.11 without -O")
    need(manifest()==(ROOT/"SHA256SUMS").read_bytes(),"file drift in R4")
    run("workload/audit.py")
    rtl=["--rtl"] if args.rtl or args.full else []
    synth=["--synth"] if args.synth else []
    for part in ("memory","quad","dispatch","verification"):
        run(part+"/audit.py",*rtl,*(synth if part in ("memory","quad") else []))
    run("tests/campaign.py",*(["--full"] if args.full else rtl))
    run("tests/test_campaign.py")
    run("physical/logical.py",*synth)
    run("physical/check.py")
    run("physical/full_gate.py")
    run("viewer.py","--check")
    crosscheck()
    print("R4 archive and selected replays verified. No physical SRAM or silicon measurement.")


if __name__=="__main__":
    main()
