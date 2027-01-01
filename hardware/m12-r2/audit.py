"""Verify the standalone M12 R2 study. Default checks need only Python 3.11+."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent


def need(ok,name):
    if not ok:
        raise ValueError(name)


def read(path):
    return json.loads((ROOT/path).read_bytes())


def manifest():
    entries=[]
    for p in sorted(ROOT.rglob("*"),key=lambda p:p.relative_to(ROOT).as_posix()):
        name=p.relative_to(ROOT).as_posix()
        if p.is_file() and name!="SHA256SUMS" and "__pycache__" not in p.parts and p.suffix!=".pyc":
            with p.open("rb") as f:
                h=hashlib.file_digest(f,"sha256").hexdigest()
            entries.append(h+"  "+name+"\n")
    return "".join(entries).encode()


def run(*a,external=False):
    cmd=[sys.executable,"-B"]
    if not external:cmd.append("-S")
    subprocess.run([*cmd,*map(str,a)],check=True,cwd=ROOT,timeout=240)


def reconcile():
    die=read("die/results.json")
    target=read("die/revision.json")
    pin=read("escape/results.json")
    net=read("noc/results.json")["model"]
    mech=read("mechanical/results.json")
    plan=read("plan/results.json")
    rtl=read("rtl/results.json")
    routed=read("physical/results.json")
    edge=die["base_edge"]
    need(die["signoff"] is False,"out-of-scope sign-off")
    need(target["die_mm"]==[22,20] and target["interposer_mm"]==[74,70],"outlines")
    need(min(mech["minimum_die_gap_mm"],mech["minimum_interposer_rim_mm"])==1,"package rim")
    need(mech["r1_uncovered_mm2"]==256 and mech["r2_contact_area_mm2"]==3488,"TIM coverage")
    need(target["stack_count"]==rtl["groups"]*target["dies"]==12,"stacks")
    need(rtl["capacity_bytes"]*target["dies"]==576_000_000_000,"capacity")
    need(net["channel_count"]*target["dies"]==target["HBM_channels"]==384,"channels")
    need(target["HBM_DQ_per_die"]*target["dies"]==pin["module"]["one_end_site_classes"]["DQ"],"DQ")
    need(edge["HBM_wires"]*12==pin["module"]["nets"]==30720,"logical/physical net count")
    need(edge["movable_edge_slack_mm"]==2 and edge["side_limit_mm"]==9.4,"edge relief")
    need(pin["selected_H1_shift_columns"]==18 and min(z["memory_rim_um"] for z in pin["per_stack"])==310,"rim")
    need(rtl["cores"]==net["core_count"]==die["cores_per_die"]==plan["clock_paths"]==64,"population")
    need(plan["rectangles"]["150"]==target["bank_count_per_core"]*64,"bank count")
    test=plan["lane_test"]
    size=routed["lane"]["placement"]
    need(test["outline_count"]*target["dies"]==target["aggregate_BF16_MAC_slots"],"lane count")
    need(test["outline_nm"]==[round(size[k]*1000) for k in ("width_um","height_um")],"lane dimensions")
    alt=routed["feedback"]
    need(test["alternative_nm"]==[round(alt["placement"][k]*1000) for k in ("width_um","height_um")],"feedback extent")
    need(min(alt["cell_delay_sensitivity"]["0.05"][m+"_ps"] for m in ("setup","hold"))>0,
         "feedback timing sweep")
    need(alt["drc_markers"]==0 and alt["placement"]["components"]==3835,"feedback layout")
    need((1416194//(test["outline_nm"][0]+2000))*(333722//(test["outline_nm"][1]+2000))==1005,
         "1 um lane clearance sensitivity")
    need(plan["links"]==127 and plan["tracks"]==127*2*(net["payload_bytes"]*8+32),"data links")
    need(routed["chiplet"]["extracted"]["setup_ps"]<0 and routed["chiplet"]["extracted"]["hold_ps"]<0,"failed reference")
    need(routed["lane"]["extracted"]["hold_ps"]>0 and routed["lane"]["extracted"]["setup_ps"]>0,"lane evidence")
    early,late=[routed[k] for k in ("chiplet","corrected")]
    need(early["mapped_cells"]==late["mapped_cells"] and late["period_ps"]==3500,"controlled rerun")
    need(early["placement"]["components"]==140252 and late["placement"]["components"]==152945,"cell counts")
    need(late["placement"]["sequential"]==early["placement"]["sequential"],"register count")
    need(late["hold_ps"]>0 and late["setup_ps"]>0,"global-route estimate")
    need(late["extracted"]["failing_hold"]==6 and late["extracted"]["hold_ps"]<0,"post-route failure")
    need(late["drc_markers"]==6638 and late["drc_by_type"]["Short"]==1281,"routing failures")
    need(early["drc_markers"]==routed["lane"]["drc_markers"]==0,"initial routes")
    need(routed["lane"]["cell_delay_sensitivity"]["0.03"]["hold_ps"]<0,"BF16 derate")
    for mode in ("lane","chiplet","corrected","feedback"):
        need(routed[mode]["skipped_enclosure"]==[f"V{i}" for i in range(1,9)],"skipped via rules")
    for item in ["X288-M12-R2-EN.pdf","mechanical/M12-R2-package.step","Explore-M12-R2.html","plan/M12-Q2-plan.gds"]:
        need((ROOT/item).stat().st_size>10000,item)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl",action="store_true",help="Re-simulate all three designs with Icarus")
    parser.add_argument("--synth",action="store_true",help="Repeat generic synthesis and Icarus tests")
    parser.add_argument("--geometry",action="store_true",help="Re-import GDS and STEP with KLayout and OCP")
    opt=parser.parse_args()
    need(__debug__,"Use Python without -O")
    need((ROOT/"SHA256SUMS").read_bytes()==manifest(),"study file manifest")
    for sub,entry in (("die","fit"),("escape","escape"),("mechanical","package"),("noc","mesh")):
        run(sub+"/"+entry+".py","--check")
        run("-m","unittest","discover","-s",sub)
    run("plan/plan.py")
    run("-m","unittest","discover","-s","plan")
    for sub in ("rtl","rtl/bf16"):
        run(sub+"/audit.py")
        if opt.rtl or opt.synth:
            with tempfile.TemporaryDirectory() as d:
                f=Path(d)/"live.json"
                run(sub+"/verify.py","--output",f,*(["--synth"] if opt.synth else []),external=True)
                live=json.loads(f.read_bytes())
                known=read(sub+"/results.json")
                for k,v in known.items():
                    if k not in ("iverilog","synthesis"):
                        need(live[k]==v,"live RTL "+k)
                if opt.synth:
                    need(known["synthesis"]==live["synthesis"],"use recorded Yosys version")
    run("rtl/feedback/trial.py",*(["--rtl"] if opt.rtl or opt.synth else []))
    run("physical/check.py")
    run("-m","unittest","discover","-s","physical")
    run("viewer.py","--check")
    if opt.geometry:
        run("plan/plan.py","--read-gds",external=True)
        run("mechanical/package.py","--read-step",external=True)
    reconcile()
    print("M12 R2 evidence verified. A full N2 GPU implementation is still outstanding.")


if __name__=="__main__":
    main()
