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



TARGETS=("core","tile","control","engine")
ROOT=P.parent
R2=next((x for x in (ROOT.parent/"m12-r2",ROOT.parent/"X288-M12-R2") if x.is_dir()),None)


def digest(path):
    with path.open("rb") as src:
        from hashlib import file_digest
        return file_digest(src,"sha256").hexdigest()


def replay(target,work,base,extract_only=False,gate_only=False):
    """Run in a new directory. No write operation targets the released designs."""
    work.mkdir(parents=True,exist_ok=False)
    archived=P/target
    env=dict(os.environ,GT=str(base),OMP_NUM_THREADS="2",QT_QPA_PLATFORM="offscreen",
             PYTHONDONTWRITEBYTECODE="1")
    env.pop("X288_STOP_GLOBAL",None)
    def run(file,*cmd):
        with (work/file).open("w") as out:
            sp.run(cmd,cwd=work,env=env,stdout=out,stderr=sp.STDOUT,check=True)
    def flow(tcl,log):
        shutil.copyfile(P/tcl,work/tcl)
        run(log,"openroad","-no_init","-threads","2","-exit",tcl)
    def expand(name):
        with gzip.open(archived/(name+".gz"),"rb") as f, (work/name).open("wb") as out:
            shutil.copyfileobj(f,out)
        require(digest(work/name)==summary[name],"archive hash "+name)
    summary=json.loads((archived/"identity.json").read_bytes())
    shutil.copyfile(base/LIB,work/"cells.lib")
    if target=="control":
        require(R2 is not None, "Place hardware/m12-r2 beside hardware/m12-r3.")
    if extract_only:
        expand("routed.def")
        shutil.copyfile(archived/"constraints.sdc",work/"global.sdc")
    elif gate_only:
        expand("routed.v")
    else:
        if target=="control":
            old=R2/"physical/corrected"
            run("strip.log",sys.executable,"-B","-S",P/"strip.py",old/"routed.def.gz","input.def")
            shutil.copyfile(old/"constraints.sdc",work/"input.sdc")
        else:
            for folder in (("core","tile") if target=="tile" else (target,)):
                for f in (ROOT/folder).glob("*.v"):
                    shutil.copyfile(f,work/f.name)
            ys=target+".ys"
            shutil.copyfile(P/ys,work/ys)
            run("synth.log","yosys","-s",ys)
            flow(target+".tcl","initial.log" if target=="engine" else "pnr.log")
            if target=="engine":
                flow("export.tcl","export.log")
                shutil.copyfile(work/"cts.def",work/"input.def")
                shutil.copyfile(work/"cts.sdc",work/"input.sdc")
        if target in ("engine","control"):
            flow("anchors.tcl","anchor.log")
            shutil.copyfile(P/"extract.tcl",work/"extract.tcl")
            for stage in (("hold","stress") if target=="engine" else ("control",)):
                flow("stress.tcl",stage+"-input.log")
                parent=work/("before-"+stage)
                parent.mkdir()
                for product in ("routed.odb","routed.def","global.sdc","detailed.spef",
                                "rcview.def","routed.v","extracted.rpt","route.drc"):
                    (work/product).rename(parent/product)
                env.update(X288_PASS=stage,X288_INPUT=str(parent))
                flow("eco.tcl",stage+"-route.log")
                if stage=="stress":
                    # The derated library guided repair only. Measure against
                    # the original nominal constraints before sweeping again.
                    (work/"global.sdc").rename(work/"repair-only.sdc")
                    shutil.copyfile(parent/"global.sdc",work/"global.sdc")
        for name in ("routed.def","routed.v"):
            if digest(work/name)!=summary[name]:
                print(name,"differs from archived run; review the new result independently.")
    if not gate_only:
        shutil.copyfile(P/"extract.tcl",work/"extract.tcl")
        flow("stress.tcl","rcx.log")
        now=(work/"rcx.log").read_text()
        old=(archived/"extraction.txt").read_text()
        pattern=r"^(?:worst slack .+|FAILING .+|SENSITIVITY .+|Found \d+ (?:partially )?unannotated drivers\.)$"
        lines=re.findall(pattern,now,re.M)
        want=re.findall(pattern,old,re.M)
        print(target,"extracted",lines)
        require(len(lines)==15 and lines==want,"extraction or derating drift")
    if extract_only:
        return
    run("cells.log","yosys","-p",
        "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v")
    if target in ("core","tile"):
        run("gate.log",sys.executable,"-B","-S",ROOT/target/"audit.py",
            "--gate",work/"routed.v",work/"cells.v")
    else:
        source=ROOT/"engine" if target=="engine" else R2/"rtl"
        sys.path.insert(0,str(source))
        import oracle
        (work/"cases.txt").write_bytes(oracle.generate()[0])
        run("compile.log","iverilog","-g2012","-s","tb_chiplet","-o","sim.vvp",
            "cells.v","routed.v",source/"tb_chiplet.sv")
        run("gate.log","vvp","sim.vvp")
    lines=[x for x in (work/"gate.log").read_text().splitlines() if x.startswith(("GATE PASS","PASS id="))]
    require(lines==(archived/"gates.txt").read_text().splitlines(),"functional regression")
    print("Gate simulation matches",target)
    if not gate_only:
        require(digest(work/"routed.def")==summary["routed.def"],"physical layout differs")
        require(digest(work/"routed.v")==summary["routed.v"],"cell netlist differs")
        require(digest(work/"route.drc")==digest(archived/"route.drc"),"router markers differ")
        print("Route, functional netlist and marker report reproduced.")


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--platform",type=Path,required=True)
    a.add_argument("--fetch",action="store_true",help="Fetch and verify only the pinned GT2N subset")
    a.add_argument("--run",choices=TARGETS)
    a.add_argument("--out",type=Path)
    opt=a.add_mutually_exclusive_group()
    opt.add_argument("--extract-only",action="store_true")
    opt.add_argument("--gate-only",action="store_true")
    args=a.parse_args()
    base=args.platform.resolve()
    platform(base,args.fetch)
    print("Seven platform files verified.")
    if args.run:
        require(args.out,"supply a new --out directory")
        replay(args.run,args.out.resolve(),base,args.extract_only,args.gate_only)
    elif args.gate_only or args.extract_only:
        a.error("supply --run")
