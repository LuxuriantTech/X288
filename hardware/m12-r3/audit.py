"""Verify the M12 R3 release without downloads. Use Python 3.11 or newer."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

ROOT=Path(__file__).resolve().parent
R2=next((x for x in (ROOT.parent/"m12-r2",ROOT.parent/"X288-M12-R2") if x.is_dir()),None)


def require(ok,why):
    if not ok:
        raise ValueError(why)


def read(name):
    return json.loads((ROOT/name).read_bytes())


def manifest():
    rows=[]
    for file in ROOT.rglob("*"):
        if (not file.is_file() or file == ROOT/"SHA256SUMS" or
                "__pycache__" in file.parts or file.suffix in (".pyc",".pyo")):
            continue
        require(not file.is_symlink(),"unexpected symlink")
        with file.open("rb") as f:
            rows.append((file.relative_to(ROOT).as_posix(),hashlib.file_digest(f,"sha256").hexdigest()))
    return "".join(f"{h}  {name}\n" for name,h in sorted(rows)).encode()


def run(module,*args,site=False):
    cmd=[sys.executable,"-B"]+([] if site else ["-S"])
    print("Checking",module,*args,flush=True)
    sp.run([*cmd,ROOT/module,*args],cwd=ROOT,check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl",action="store_true",help="Run Icarus and the injected RTL faults.")
    parser.add_argument("--geometry",action="store_true",help="Reopen the stream and damage four copies using KLayout.")
    args=parser.parse_args()
    require(__debug__ and sys.version_info>=(3,11),"Use Python >=3.11 without -O.")
    require(R2 is not None,"Keep the R2 hardware directory alongside R3.")
    require(manifest()==(ROOT/"SHA256SUMS").read_bytes(),"R3 source or artifact drift")
    require((ROOT/"X288-M12-R3-EN.pdf").read_bytes().startswith(b"%PDF-"),"review PDF")
    flags=["--rtl"] if args.rtl else []
    for part in ("core","tile","engine"):
        run(part+"/audit.py",*flags)
    run("engine/test_engine.py")
    run("hbm/audit.py")
    run("hbm/extract_r2.py",R2)
    if args.geometry:
        run("hbm/stream.py","--read-gds","--negative-tests",site=True)
    run("physical/test_layout.py")
    run("physical/check.py")
    run("diagnosis/test_audit.py")
    run("diagnosis/audit.py")
    p=read("physical/results.json")
    base=read("diagnosis/results.json")["corrected"]
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("control","engine"):
            d=Path("physical")/name
            check=Path(tmp)/f"{name}.json"
            run("diagnosis/audit.py","--inspect",d/"routed.def.gz","--drc",d/"route.drc","--output",check)
            row=read(f"diagnosis/{name}.json")
            require(json.loads(check.read_bytes())==row,"diagnosis drift")
            require(row["placement"]["cells"]==p[name]["placement"]["components"],"instance census")
            same=row["topology"]["collapsed_sha256"]==base["topology"]["collapsed_sha256"]
            require(same==(name=="control"),"buffer-collapsed control connectivity")
    run("viewer.py","--check")
    print("Verified R3 evidence and manifest. No new timing, manufacturing or system test is implied.")


if __name__=="__main__":
    main()
