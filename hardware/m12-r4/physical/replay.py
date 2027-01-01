"""Replay the academic GT2N R4 cluster trials on Linux. No implicit downloads."""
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



TARGETS=("cluster","dispatch")
ROOT=P.parent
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
    sys.path.insert(0,str(ROOT/"tests"))
    import campaign,split
    dispatch=target=="dispatch"
    if extract_only:
        expand("routed.def")
        shutil.copyfile(archived/"constraints.sdc",work/"global.sdc")
    elif gate_only:
        expand("routed.v")
    else:
        (split.dispatch if dispatch else split.export)(work)
        shutil.copyfile(P/(target+".ys"),work/(target+".ys"))
        run("synth.log","yosys","-s",target+".ys")
        shutil.copyfile(P/"extract.tcl",work/"extract.tcl")
        flow(target+".tcl","initial.log")
        for stage in range(1):
            flow("stress.tcl",f"before{stage}.log")
            parent=work/f"before{stage}"
            parent.mkdir()
            for item in ("routed.odb","routed.def","global.sdc","detailed.spef","rcview.def",
                         "routed.v","extracted.rpt","route.drc"):
                (work/item).rename(parent/item)
            env["X288_INPUT"]=str(parent)
            shutil.copyfile(parent/"global.sdc",work/"global.sdc")
            flow("eco.tcl",f"repair{stage}.log")
        require(digest(work/"routed.def")==summary["routed.def"],"placement or routing drift")
        require(digest(work/"routed.v")==summary["routed.v"],"netlist drift")
        require(digest(work/"route.drc")==digest(archived/"route.drc"),"DRC drift")
    if not gate_only:
        shutil.copyfile(P/"extract.tcl",work/"extract.tcl")
        flow("stress.tcl","rcx.log")
        pattern=r"^(?:worst slack .+|FAILING .+|SENSITIVITY .+|Found \d+ (?:partially )?unannotated drivers\.)$"
        measured=re.findall(pattern,(work/"rcx.log").read_text(),re.M)
        want=re.findall(pattern,(archived/"extraction.txt").read_text(),re.M)
        require(len(measured)==15 and measured==want,"extraction or derating drift")
        for row in json.loads((archived/"periods.json").read_bytes()):
            n=row["period_ps"]
            env["X288_PERIOD_PS"]=str(n)
            flow("reclock.tcl",f"period-{n}.log")
            values=re.findall(r"^(?:PERIOD_PS|worst slack (?:max|min)|FAILING (?:max|min)) ([-.\d]+)",
                              (work/f"period-{n}.log").read_text(),re.M)
            require(list(map(float,values))==[row[k] for k in ("period_ps","setup_ps","hold_ps","setup_failures","hold_failures")],"period drift")
        if dispatch:
            original=(work/"global.sdc").read_bytes()
            try:
                (work/"global.sdc").write_bytes(original+b"\nset_timing_derate -cell_delay -early 0.9500\nset_timing_derate -cell_delay -late 1.0500\n")
                for row in json.loads((archived/"periods_5.json").read_bytes()):
                    n=row["period_ps"]
                    env["X288_PERIOD_PS"]=str(n)
                    flow("reclock.tcl",f"shifted-{n}.log")
                    values=re.findall(r"^(?:PERIOD_PS|worst slack (?:max|min)|FAILING (?:max|min)) ([-.\d]+)",
                                      (work/f"shifted-{n}.log").read_text(),re.M)
                    require(list(map(float,values))==[row[k] for k in ("period_ps","setup_ps","hold_ps","setup_failures","hold_failures")],"shifted period drift")
            finally:
                (work/"global.sdc").write_bytes(original)
        print(target,"extraction and static timing matched")
    if not extract_only:
        run("cells.log","yosys","-p",
            "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v")
        fn=campaign.dispatch_gate if dispatch else campaign.gate_replay
        fn(work,[work/"cells.v",work/"routed.v"])
        require((work/"trace.txt").read_bytes().replace(b"\r\n",b"\n")== (archived/"gate.txt").read_bytes(),"functional gate trace drift")
        print(target,"mapped cells matched the recorded job trace")



if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--platform",type=Path,required=True)
    a.add_argument("--fetch",action="store_true",help="Fetch and verify only the pinned GT2N subset")
    a.add_argument("--run",choices=TARGETS)
    a.add_argument("--out",type=Path)
    opt=a.add_mutually_exclusive_group()
    opt.add_argument("--extract-only",action="store_true")
    opt.add_argument("--gate-only",action="store_true")
    opt.add_argument("--full-gate",action="store_true",help="Run both full workloads on the final dispatch cell netlist")
    args=a.parse_args()
    base=args.platform.resolve()
    platform(base,args.fetch)
    print("Seven platform files verified.")
    if args.full_gate:
        require(args.run=="dispatch" and args.out,"select dispatch and an unused --out")
        import full_gate
        dest=args.out.resolve()
        dest.mkdir(parents=True,exist_ok=False)
        shutil.copyfile(base/LIB,dest/"cells.lib")
        for label in ("serial","parallel"):
            full_gate.run(dest/label,label)
    elif args.run:
        require(args.out,"supply a new --out directory")
        replay(args.run,args.out.resolve(),base,args.extract_only,args.gate_only)
    elif args.gate_only or args.extract_only:
        a.error("supply --run")
