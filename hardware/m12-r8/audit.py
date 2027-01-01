"""Verify the standalone R8 archive or replay its hardware tests."""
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
    def read(name):
        return json.loads((ROOT/name).read_bytes())
    totals = read("synthesis/results/summary.json")
    bank = read("physical/summary.json")
    study = read("sim/results.json")
    compare = read("synthesis/comparison/summary.json")
    need(totals["modules"]["m12_core"] == 256 and totals["modules"]["m12_math"] == 8,
         "Hierarchy")
    need(totals["modules"]["m12_bank"] == totals["sram_macros"] == 32, "SRAM count")
    for f, h in read("synthesis/results/inputs.json").items():
        if f in study["sources"]:
            need(h == study["sources"][f], "Mapped and simulated source mismatch")
    need(totals["stdcells"] == compare["PARALLEL_1"]["stdcells"] and
         totals["stdcells"] - compare["PARALLEL_0"]["stdcells"] == 79853, "Mapping delta")
    need(bank["macro"]["instances"] == 1 and bank["fair"] == 1 and
         bank["route"]["drt_markers"][-1] == 0, "Isolated physical result")
    need(bank["gate"]["cycles"] == read("memory/verified.json")["modes"]["1"]["cycles"] == 16721,
         "Gate and RTL test scope")
    need(all(row["hold_ns"] > 0 and row["setup_ns"] > 0 for row in bank["timing"].values()),
         "Isolated bank timing drift")
    pdf = (ROOT/"X288-M12-R8-EN.pdf").read_bytes()
    need(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), "Report")
    svg = ET.parse(ROOT/"synthesis/results/floorplan.svg").getroot()
    need(svg.tag.endswith("}svg"), "Floorplan")
    print("PASS M12 R8 | 256 cores | 32 arbitrated SRAMs | 1,522 clocks | hierarchy placed | one bank routed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="Run the component benches and five selected frames")
    mode.add_argument("--full", action="store_true", help="Run the component benches and all 13 frames")
    args = parser.parse_args()
    need(manifest() == (ROOT/"SHA256SUMS").read_bytes(), "R8 inventory or content mismatch")
    flags = ["--rtl"] if args.rtl or args.full else []
    run("memory/audit.py", *flags)
    run("math/audit.py", *flags)
    run("sim/run.py", *(["--full"] if args.full else flags))
    run("physical/audit.py")
    run("synthesis/audit.py")
    run("viewer.py", "--check")
    summary()


if __name__ == "__main__":
    main()
