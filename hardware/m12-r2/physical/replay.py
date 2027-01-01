"""Replay the academic GT2N trials on Linux. No implicit downloads."""
import argparse
from hashlib import sha256
from pathlib import Path
import gzip, re
import subprocess as sp
import sys, os, shutil, tempfile, tarfile, io, json

P = Path(__file__).resolve().parent
REV = '6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a'
ARCHIVE = 'Openroad_example/gt2n_openroad_runscripts_no_work_20260601.tar.gz'
BUNDLE = '54ddd6459df24ce127bcd0cc9a83bef30957d1a16144a4a253f5dabb37b925d1'
PLATFORM = 'gt2n_openroad_run/OpenROAD-flow-scripts/flow/platforms/gt2n/'
LIB = 'lib/gt2_6t_w31_lvt_tt_0p7v25c.lib'
CHECKS = {
    'techlib/gt2_tech.lef':'b92496071aa09cd07c5ae9a0b7e126202700fe6a50e1ec6096c578107ec4b0ea',
    'rcx_patterns.rules':'baf144848bfa9aa018d6ca61113d86e4610bec206e8ae24b9b1c9cf88532f533',
    LIB: '64301c8a4845e9fc4c6f128901db48ff3ca39437e7242ae660a2ebf69efe0bbc',
    'lef/gt2_6t_w31_lvt.lef': '7d828cf7412b71fbcd6845f79878cc561848702b422d0c812fa1dc79c9a1401f',
    'techlib/gt2_fspdn_tech.lef': '6715d5a7184a154f279fca01116e729dbc657d11ac88fd3492f3f2fd7b2a097f',
    'setRC_fspdn.tcl': '5d6b664b58ac53a4283c2eb3e3c2fe924495bc8f1de37cc83404c8de41637965',
    'make_tracks_fspdn.tcl': '0e8f470a9d947a84e1607b56b8edccbcca04bbd8a314960f251b42afe3ee20e9',
}


def require(ok, name):
    if not ok:
        raise ValueError(name)


def platform(folder, fetch):
    if fetch:
        import urllib.request
        folder.mkdir(parents=True, exist_ok=False)
        url = f'https://raw.githubusercontent.com/azadnaeemi/GT2N/{REV}/{ARCHIVE}'
        with urllib.request.urlopen(url,timeout=60) as src:
            buf = src.read(4_000_000)
        require(sha256(buf).hexdigest()==BUNDLE, "GT2N archive")
        with tarfile.open(fileobj=io.BytesIO(buf),mode='r:gz') as arc:
            for name in CHECKS:
                item = arc.getmember(PLATFORM+name)
                require(item.isfile() and item.size<2_000_000, name)
                payload = arc.extractfile(item).read()
                require(sha256(payload).hexdigest()==CHECKS[name], name)
                dest=folder/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(payload)
    for name,value in CHECKS.items():
        require(sha256((folder/name).read_bytes()).hexdigest()==value, name)


def replay(target, work, base):
    feedback = target=="feedback"
    lane = target in ("lane","feedback")
    corrected = target=="corrected"
    source = P.parent/"rtl"
    if lane:
        source=source/("feedback" if feedback else "bf16")
    work.mkdir(parents=True, exist_ok=False)
    top="m12_bf16_mac" if lane else "m12_chiplet"
    bench="tb_bf16" if lane else "tb_chiplet"
    ys,tcl=("lane.ys","lane.tcl") if lane else ("map.ys","implementation.tcl")
    if feedback:
        top,bench="m12_feedback","tb_feedback"
        ys,tcl="feedback.ys","feedback.tcl"
        shutil.copyfile(source.parent/"bf16/m12_bf16_mac.v",work/"m12_bf16_mac.v")
    for f in (source/(top+".v"), source/(bench+".sv"), P/ys, P/tcl, P/"classes.tcl"):
        shutil.copyfile(f,work/f.name)
    shutil.copyfile(base/LIB,work/"cells.lib")
    env=dict(os.environ,GT=str(base),OMP_NUM_THREADS="2",QT_QPA_PLATFORM="offscreen",
             PYTHONDONTWRITEBYTECODE="1")
    def run(name,cmd):
        with (work/name).open("w") as log:
            sp.run(cmd,check=True,cwd=work,env=env,stdout=log,stderr=sp.STDOUT)
    run("synth.log",["yosys","-s",ys])
    run("cells.log",["yosys","-p",
        "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v"])
    def flow(tcl,log):
        shutil.copyfile(P/tcl,work/tcl)
        run(log,["openroad","-no_init","-threads","2","-exit",tcl])
    flow(tcl,"pnr.log")
    if corrected:
        flow("ports.tcl","ports.log")
        (work/"gr.odb").replace(work/"start.odb")
        (work/"global.sdc").replace(work/"start.sdc")
        flow("finish.tcl","finish.log")
        flow("detail.tcl","detail.log")
    shutil.copyfile(P/"extract.tcl",work/"extract.tcl")
    flow("stress.tcl","sweep.log")
    nominal,sep,sweep=(work/"sweep.log").read_text().partition("SENSITIVITY ")
    require(bool(sep),"missing derate results")
    (work/"rcx.log").write_text(nominal)
    (work/"stress.txt").write_text(sep+sweep)
    run("pairs.log",["openroad","-no_init","-threads","2","-exit","classes.tcl"])
    sys.path.insert(0,str(source))
    if feedback:
        import trial
        trial.verify(mapped=work)
        a=trial.vectors()
        (work/"feedback.txt").write_text(a[0])
        print("Feedback gates, timing and routing outputs",work)
        return
    if lane:
        import bf16_oracle
        data=bf16_oracle.vectors()[0]
    else:
        import oracle
        data=oracle.generate()[0]
    (work/("vectors.txt" if lane else "cases.txt")).write_bytes(data)
    for netlist,log in ([("routed.v","gate.log")] if lane else
                        [("mapped.v","gate.log"),("global.v","post.log"),("routed.v","final.log")]):
        run("compile-"+log,["iverilog","-g2012","-s",bench,"-o","sim.vvp",
                            "cells.v",netlist,bench+".sv"])
        run(log,["vvp","sim.vvp"])
        lines=[l for l in (work/log).read_text().splitlines() if l.startswith("PASS")]
        expected=(P/target/"gates.txt").read_text().splitlines()
        require(lines==expected, "cell-level replay "+log)
    print("New outputs",work)
    print("Compare the new placement, congestion, setup, hold and DRT results before acceptance.")


def extract(target,work,base):
    # Recalculate timing straight from the supplied DEF without placement or synthesis.
    work.mkdir(parents=True,exist_ok=False)
    files=P/target
    with gzip.open(files/"routed.def.gz","rb") as src,(work/"routed.def").open("wb") as out:
        shutil.copyfileobj(src,out)
    shutil.copyfile(files/"constraints.sdc",work/"global.sdc")
    for script in ("extract.tcl","stress.tcl"):
        shutil.copyfile(P/script,work/script)
    with (work/"rcx.log").open("w") as log:
        sp.run(["openroad","-no_init","-threads","2","-exit","stress.tcl"],
            cwd=work,env=dict(os.environ,GT=str(base),OMP_NUM_THREADS="2",QT_QPA_PLATFORM="offscreen"),
            stdout=log,stderr=sp.STDOUT,check=True)
    pattern=r"^(?:worst slack .+|FAILING .+|Found \d+ (?:partially )?unannotated drivers\.)$"
    nominal,sep,sweep=(work/"rcx.log").read_text().partition("SENSITIVITY ")
    require(sep and (sep+sweep).strip()==(files/"stress.txt").read_text().strip(),
            "sensitivity results differ from recorded toolchain")
    current=re.findall(pattern,nominal,re.M)
    ref=re.findall(pattern,(files/"extraction.txt").read_text(),re.M)
    print(target,current)
    require(len(ref)==6 and current==ref,"RCX summary differs from recorded toolchain")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--platform",type=Path,required=True)
    p.add_argument("--fetch",action="store_true",help="Fetch the seven pinned files into a new directory")
    p.add_argument("--run",choices=("lane","chiplet","corrected","feedback"))
    p.add_argument("--out",type=Path)
    p.add_argument("--extract-only",action="store_true",help="Recompute timing and derates from the archived detailed DEF")
    opt=p.parse_args()
    base=opt.platform.resolve()
    platform(base,opt.fetch)
    print("Seven GT2N platform files match the pinned inputs.")
    if opt.run:
        require(opt.out,"--out is required with --run")
        (extract if opt.extract_only else replay)(opt.run,opt.out.resolve(),base)
    elif opt.extract_only:
        p.error("--extract-only requires --run")
