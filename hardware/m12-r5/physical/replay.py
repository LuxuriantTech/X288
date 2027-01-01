"""Replay M12 R5 with pinned public technology views. Use a fresh Linux directory."""
import argparse, gzip, hashlib, json, os, re, shutil, subprocess as sp, sys
from pathlib import Path

P=Path(__file__).resolve().parent
ROOT=P.parent
TOPS=("memory","initial","aligned")
STD="sg13g2_stdcell_typ_1p20V_25C.lib"


def need(ok,name):
    if not ok: raise ValueError(name)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()


def platform(folder,fetch):
    if fetch:
        import urllib.request as ur
        folder.mkdir(parents=True,exist_ok=False)
    for name,url,digest,size in read(P/"sources.json"):
        dest=folder/name
        if fetch:
            need(url.startswith("https://raw.githubusercontent.com/") and dest.parent==folder,"source")
            with ur.urlopen(url,timeout=60) as res:raw=res.read(size+1)
            need(len(raw)==size and hashlib.sha256(raw).hexdigest()==digest,name)
            dest.write_bytes(raw)
        need(sha(dest)==digest,name)
    print("Verified pinned IHP and OpenROAD platform files.",flush=True)


def prepare(work,design,platform):
    work.mkdir(parents=True,exist_ok=False)
    for f in P.glob("*.tcl"):
        shutil.copyfile(f,work/f.name)
    files=[*sorted((ROOT/"rtl").glob("*.v")),ROOT/"memory/m12_sram.v",
           *sorted((ROOT/"memory/models").glob("*_512x*.v"))]
    for f in files:shutil.copyfile(f,work/f.name)
    shutil.copyfile(platform/STD,work/"cells.lib")
    body=(P/"build.ys").read_text()
    if design=="memory":body=body.replace("-top m12_dispatch","-top m12_sram")
    (work/"synth.ys").write_text(body,encoding="utf-8",newline="\n")


def replay(design,stage,work,kit):
    prepare(work,design,kit)
    env=dict(os.environ,I=str(kit),DESIGN="bank" if design=="memory" else "octa",
             QT_QPA_PLATFORM="offscreen",OMP_NUM_THREADS="2",PYTHONDONTWRITEBYTECODE="1")
    env.pop("R5_EXTRACTED",None)
    if design!="aligned":env["R5_INITIAL"]="1"
    else:env.pop("R5_INITIAL",None)

    def launch(log,*cmd):
        with (work/log).open("wb") as fd:
            sp.run(cmd,cwd=work,env=env,check=True,stdout=fd,stderr=sp.STDOUT)

    def flow(tcl,log=None):
        launch(log or tcl+".log","openroad","-threads","2","-no_init","-exit",tcl+".tcl")

    def verify(path,filename=None):
        expected=read(P/design/"identity.json")
        key=filename or path
        need(sha(work/path)==expected[key],design+" "+key+" differs from archived run")
        print("Matched",key,flush=True)

    def expand(filename):
        with gzip.open(P/design/(filename+".gz"),"rb") as f,(work/filename).open("wb") as dst:
            shutil.copyfileobj(f,dst)
        verify(filename)

    if stage=="gate":
        need(design in ("initial","aligned"),"gate test requires the complete dispatch block")
        expand("global.v")
        launch("cells.log","yosys","-p",
               "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v")
        sys.path.insert(0,str(ROOT/"tests"))
        import campaign as c
        src=[work/"global.v",work/"cells.v",*sorted((ROOT/"memory/models").glob("*.v"))]
        c.compile_rtl(work,0,8,src,("FUNCTIONAL","MAPPED"))
        (work/"drive.txt").write_bytes(c.drive(c.program()))
        launch("functional.log","vvp","sim.vvp","+MODE=6")
        need((work/"trace.txt").read_bytes().replace(b"\r\n",b"\n")==
             (P/design/"cell_readback.txt").read_bytes(),"functional gate replay")
        print("Complete gate readback matched.")
        return
    if stage=="extract":
        expand("routed.def")
        shutil.copyfile(P/design/"final.sdc",work/"final.sdc")
    else:
        launch("synth.log","yosys","-s","synth.ys")
        verify("mapped.v")
        if stage=="synth":return
        flow("floor")
        flow("place")
        if design=="aligned":
            flow("refine")
            verify("eco1.def","global.def")
            need((work/"electrical1.rpt").stat().st_size==0,"global interface limits")
            shutil.copyfile(work/"eco1.odb",work/"gr.odb")
            flow("pins")
            need("DRT-0418" not in (work/"pins.log").read_text(),"off-grid warning")
            for scale in ("1","3"):
                env["LOAD_SCALE"]=scale
                flow("ir","ir"+scale+".log")
                verify("VDD_"+scale+".csv")
                verify("VSS_"+scale+".csv")
        else:verify("gr.def","global.def")
        if stage=="grid":return
        flow("route")
        verify("routed.def")
        verify("routed.v")
        need((work/"route.drc").stat().st_size==0,"route markers")
    # Canonical extraction always starts from the exported DEF, even after routing.
    flow("reload")
    for corner in ("typ","slow","fast"):
        env.update(MODE="routed",CORNER=corner)
        name="routed-"+corner
        flow("corners",name+".log")
        pattern=r"^(?:worst slack .+|FAILURES .+|SRAM_OUTS .+|tns .+|COMPLETE .+)$"
        actual=re.findall(pattern,(work/(name+".log")).read_text(),re.M)
        reference=re.findall(pattern,(P/design/(name+".log")).read_text(),re.M)
        need(len(actual)>=6 and reference==actual,corner+" STA")
        print("Matched",corner,"timing")
    if design=="aligned":
        flow("failing","fail40.log")
        need((work/"slow-failures.rpt").read_bytes()==(P/design/"slow-failures.rpt").read_bytes(),"40 ns endpoints")
        for corner in ("typ","slow","fast"):
            env["CORNER"]=corner
            name="check41-"+corner
            flow("sensitivity",name+".log")
            for trial in (name+".rpt","rules41-"+corner+".rpt","sensitivity.sdc"):
                need((work/trial).read_bytes()==(P/design/trial).read_bytes(),trial)
        print("Matched 40 ns failing paths and 41 ns sensitivity.")
    if design != "memory":
        env["R5_EXTRACTED"]="1"
        for scale in ("1","3"):
            env["LOAD_SCALE"]=scale
            flow("ir","extracted_ir"+scale+".log")
            for rail in ("VDD","VSS"):
                file=rail+"_"+scale+".csv"
                verify(file,"extracted_"+file)
                (work/file).rename(work/("extracted_"+file))


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--platform",type=Path,required=True)
    a.add_argument("--fetch",action="store_true",help="Download the pinned subset to a new directory")
    a.add_argument("--run",choices=TOPS)
    a.add_argument("--stage",choices=("synth","grid","full","extract","gate"),default="synth")
    a.add_argument("--out",type=Path)
    opt=a.parse_args()
    base=opt.platform.resolve()
    platform(base,opt.fetch)
    if opt.run:
        need(opt.out,"pass --out NEW_DIRECTORY")
        replay(opt.run,opt.stage,opt.out.resolve(),base)
