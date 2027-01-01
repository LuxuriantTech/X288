"""Verify the standalone X288 M12 R5 archive. No network access."""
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


def check_studies():
    d=read("tests/results.json")
    t=read("tests/large.json")
    need(len(d["runs"])==58 and len(list((ROOT/"tests/traces").glob("*.gz")))==62,"live trace coverage")
    need(d["inference"]["samples"]==1797 and d["inference"]["descriptors"]==17970,"complete test split")
    need(d["training"]["changed_parameters"]==217,"small network coverage")
    need(t["result"]["parameters"]==1210 and t["result"]["changed_parameters"]==1018,"large network")
    need(t["cpu_full_test"]["final"]["correct"]<t["cpu_full_test"]["initial"]["correct"],"lost negative result")
    for n in ("c4","c8"):
        need(t[n]["stores"]==13064 and t[n]["bf16_terms"]==169340,"standalone jobs")
    for n in ("low","xor"):
        for workers in ("4","8"):
            both=d["runs"]["c"+workers+"_"+n+"_parallel"]
            single=d["runs"]["c"+workers+"_"+n+"_serial"]
            need(both["cycles"]<single["cycles"] and both["finished"][0]>single["finished"][0],
                 "paired scheduling trade-off")
            need(single["simultaneous_compute_cycles"]==0 and both["simultaneous_compute_cycles"]>0,
                 "missing issue evidence")
    tiled=read("stream/results.json")
    for mapping in ("low","xor","low_burst","xor_burst"):
        y=tiled[mapping]
        need(y["writes"]==77925 and y["readbacks"]==150 and y["transfers"]==(78108 if mapping.endswith("_burst") else 156150)
             and y["operations"]==20160 and y["bf16_terms"]==1152000,"tile sizes")
        need(y["total"]==y["execution"]+y["transfers"],"elapsed time")
    need(tiled["low"]["predictions"]==tiled["xor"]["predictions"],"tile outputs")
    record=read("physical/results.json")
    for v in ("initial","aligned"):
        g=record[v]["functional"]
        p=d["runs"]["c8_low_parallel"]
        need(g["cycles"]==p["cycles"] and g["readbacks"]==p["readback_words"],"logical vs physical evidence")
    need(read("physical/connections.json")["strips"]==1280,"coverage of supply strips")
    need(record["aligned"]["off_grid"]==0,"off-track pins")
    need(record["aligned"]["static_power"]["3"]["VDD"]["worst_mv"]>
         record["aligned"]["static_power"]["1"]["VDD"]["worst_mv"],"load sensitivity")
    need((ROOT/"X288-M12-R5-EN.pdf").read_bytes().startswith(b"%PDF-"),"report")


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--rtl",action="store_true",help="Icarus component tests and three selected workloads")
    a.add_argument("--full",action="store_true",help="Re-simulate all 66 RTL cases")
    args=a.parse_args()
    need(__debug__ and sys.version_info>=(3,11),"Use Python >=3.11 without -O")
    need(manifest()==(ROOT/"SHA256SUMS").read_bytes(),"file drift in R5")
    for study in ("training","inference","network"):run(study+"/audit.py")
    rtl=["--rtl"] if args.rtl or args.full else []
    for study in ("memory","rtl"):run(study+"/audit.py",*rtl)
    run("tests/campaign.py",*(["--full"] if args.full else rtl))
    run("tests/large.py",*(["--full"] if args.full else []))
    run("stream/run.py",*(["--full"] if args.full else []))
    run("stream/test_stream.py")
    run("stream/score.py")
    run("tests/test_campaign.py")
    run("physical/check.py")
    run("physical/test_contacts.py")
    run("physical/test_signals.py")
    run("viewer.py","--check")
    check_studies()
    print("M12 R5 archive verified. Functional and layout evidence only.")


if __name__=="__main__":
    main()
