"""Verify the standalone R7 archive or replay its hardware tests."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent


def need(test, message):
    if not test:
        raise ValueError(message)


def manifest():
    rows = []
    for path in ROOT.rglob("*"):
        if (not path.is_file() or path == ROOT / "SHA256SUMS" or
                "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")):
            continue
        need(not path.is_symlink(), "Unexpected symlink")
        rows.append((path.relative_to(ROOT).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()))
    return "".join(f"{h}  {name}\n" for name, h in sorted(rows)).encode()


def run(module, *flags):
    print("Checking", module, *flags, flush=True)
    subprocess.run([sys.executable, "-B", "-S", module, *flags], cwd=ROOT, check=True)


def summary():
    frames = json.loads((ROOT/"block/results.json").read_bytes())["frames"]
    pairs = json.loads((ROOT/"block/pairs.json").read_bytes())["tests"]
    need(len(frames) == 23 and len(pairs) == 7, "Scope")
    for start in range(0, 18, 6):
        group = frames[start:start+6]
        need(len({f["output_sha256"] for f in group}) == 1, "Output mismatch")
        need([f["counters"]["cycles"] for f in group] == [2835, 2313, 2185, 1811, 1289, 1161],
             "Timing change")
        need([f["words"] for f in group] == [2112]*3+[1088]*3, "Payload change")
    need(frames[5]["output_sha256"] == pairs[2]["valid_outputs"][0], "Cold output drift")
    need(pairs[2]["counters"]["cycles"] == 1883 and pairs[5]["valid_outputs"] == [],
         "Unexpected paired run")
    pdf = (ROOT/"X288-M12-R7-EN.pdf").read_bytes()
    need(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), "Report")
    svg = ET.parse(ROOT/"architecture.svg").getroot()
    need(svg.tag.endswith("}svg"), "Diagram")
    print("PASS M12 R7 | 256 cores | 2,835 to 1,161 cycles | two contexts in 1,883 cycles")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="Live RTL with seven selected single frames")
    mode.add_argument("--full", action="store_true", help="Live RTL with all 23 single frames")
    args = parser.parse_args()
    need(manifest() == (ROOT/"SHA256SUMS").read_bytes(), "R7 file inventory or contents changed")
    flags = ["--rtl"] if args.rtl or args.full else []
    run("model/audit.py")
    run("quality/audit.py")
    run("block/banks.py")
    run("array/audit.py", *flags)
    run("transfer/audit.py", *flags)
    run("block/audit.py", *(["--full"] if args.full else flags))
    run("block/reuse.py", *flags)
    run("viewer.py", "--check")
    summary()


if __name__ == "__main__":
    main()
