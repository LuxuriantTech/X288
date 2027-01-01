"""Verify the M12 package. Optional live checks use external CAD and HDL tools."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent
B=ROOT/"board"
sys.path.insert(0,str(B))
import parity
import routing
import layout
import generate


def need(ok,why):
    if not ok:
        raise ValueError(why)


def read(path):
    return json.loads((ROOT/path).read_bytes())


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def manifest():
    rows=[]
    for p in ROOT.rglob("*"):
        rel=p.relative_to(ROOT)
        if p.is_file() and rel.as_posix()!="SHA256SUMS" and "__pycache__" not in rel.parts:
            rows.append((rel.as_posix(),sha(p)))
    return "".join(h+"  "+name+"\n" for name,h in sorted(rows))


def run(*args,cwd=ROOT):
    subprocess.run([sys.executable,"-B",*map(str,args)],cwd=cwd,check=True,timeout=350)


def validate_reports(erc,drc):
    for record in (erc,drc):
        need(set(record["included_severities"])=={"warning","error","exclusion"},"severity scope")
    need(len(erc["sheets"])==37 and not any(s["violations"] for s in erc["sheets"]),"ERC")
    need({c["key"] for c in erc["ignored_checks"]}<={"simulation_model_issue"},"ERC disabled checks")
    for field in ("violations","schematic_parity","unconnected_items","ignored_checks"):
        need(drc[field]==[],field)


def live_cad():
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        project=tmp/"kicad"
        shutil.copytree(B/"kicad",project)
        def cad(*args):
            subprocess.run(["kicad-cli",*map(str,args)],cwd=project,check=True,timeout=600)
        cad("sch","erc","--severity-all","--format","json","--exit-code-violations",
            "-o",tmp/"erc.json","M12.kicad_sch")
        cad("sch","export","netlist","--format","kicadxml","-o",tmp/"model.xml","M12.kicad_sch")
        cad("pcb","drc","--all-track-errors","--refill-zones","--severity-all","--schematic-parity",
            "--units","mm","--exit-code-violations","--format","json","-o",tmp/"drc.json","M12.kicad_pcb")
        validate_reports(read(tmp/"erc.json"),read(tmp/"drc.json"))
        print("Fresh KiCad export",parity.audit(tmp/"model.xml",project/"M12.kicad_pcb"))


def evidence():
    for path in ROOT.rglob("*.py"):
        ast.parse(path.read_bytes(),str(path))
    for path in ROOT.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
            if target.startswith("https://"):
                continue
            local=(path.parent/target.split("#")[0]).resolve()
            need(local.is_relative_to(ROOT) and local.exists(),(path,target))
    for p in ("die/fit.py","die/feed.py","engineering/screen.py"):
        run(p,"--check")
    for folder in ("engineering","die"):
        run("-m","unittest","discover","-s",folder,"-q")
    run("memory/audit.py")
    report=read("die/results.json")
    need(report["signoff"] is False and report["cores_per_die"]==64,"silicon boundary")
    need(abs(sum(report["per_die_area_mm2"].values())-400)<.00001,"area balance")
    need(report["host_center_L1_mm"]==109.25,"host reference")
    run("board/routing.py","--check")
    run("board/view.py","--check")
    data=read("board/routing.json")
    pcb=B/"kicad/M12.kicad_pcb"
    parity_result=parity.audit(B/"netlist.xml",pcb)
    for k in ("components","contacts","nets"):
        need(parity_result[k]==data[k],k)
    print("Netlist and PCB",parity_result)
    validate_reports(read("board/erc.json"),read("board/drc.json"))
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td)
        generate.generate(tmp)
        names={p.relative_to(tmp) for p in tmp.rglob("*") if p.is_file()}
        need(names=={p.relative_to(B/"kicad") for p in (B/"kicad").rglob("*") if p.is_file()},
             "missing or extra project files")
        for rel in names:
            if rel.suffix!=".kicad_pcb":
                need(sha(tmp/rel)==sha(B/"kicad"/rel),rel)
        # Native files have been rewritten and filled by KiCad. Compare assignments and
        # actual segments, vias, zones and reference coverage in the two checks above.
        again=parity.audit(B/"netlist.xml",tmp/"M12.kicad_pcb")
        need(parity_result==again,"unfilled project")
    m=read("mechanical/assembly.json")
    need(m["step_readback"]["step_sha256"]==sha(ROOT/"mechanical/M12-integrated.step"),"STEP")
    need(m["positive_volume_intersections"]==0 and m["electrical_references"]==data["components"],
         "mechanical mismatch")
    need(len(m["initial_affected_pairs"])==34 and not m["pairs_in_conflict_with_0p20mm_per_edge_growth"],
         "mechanical sensitivity")
    rtl=read("rtl/results.json")
    need(rtl["capacity_bytes"]==576_000_000_000==12*rtl["bank_bytes"],"HBM count")
    for file,h in rtl["source_sha256"].items():
        need(sha(ROOT/"rtl"/file)==h,file)
    f=rtl["fabric"]
    need(f["accepted"]==f["responses"]+f["cancelled"],"transactions")
    r=rtl["gemv"]
    need(len(r["cpu_results"])==32 and r["signed_int8_macs"]==16384,"INT8 fixture")
    need(len(layout.build()["pairs"])==data["serial_pairs"],"serial pairs")


def replay_hdl(synth):
    with tempfile.TemporaryDirectory() as td:
        out=Path(td)/"rtl.json"
        run("rtl/verify.py","--output",out,*(["--synth"] if synth else []))
        a,b=read(out),read("rtl/results.json")
        # Simulator banners vary by distribution. Vector digests and every counter must match.
        for value in (a,b):
            value.pop("iverilog")
            if not synth:
                value.pop("synthesis",None)
        need(a==b,"live M12 hardware replay")
    print("Replayed M12 RTL and independent CPU traces.")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Run without Python optimization flags")
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("rtl","synth","cad","step"):
        parser.add_argument("--"+name,action="store_true")
    args=parser.parse_args()
    need(manifest()==(ROOT/"SHA256SUMS").read_text(encoding="utf-8"),"manifest")
    evidence()
    if args.rtl or args.synth:
        replay_hdl(args.synth)
    if args.cad:
        live_cad()
    if args.step:
        run("mechanical/assembly.py","--check")
    print("M12 study verified. Physical and fabrication approvals remain open.")
