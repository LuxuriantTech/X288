"""Audit captured R6 transactions, or replay with Icarus Verilog and vvp."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
R5 = ROOT / "r5"
CONFIGS = (1, 3, 8, 32)
MODELS = sorted((R5 / "memory/models").glob("*.v"))
SOURCES = [*sorted((R5 / "rtl").glob("*.v")), R5 / "memory/m12_sram.v", *MODELS]
FABRIC = ROOT / "m12_fabric.v"
BENCH = ROOT / "tb.sv"
MUTANTS = {
    "lose_blocked_reply": (1, "RESP: if (rsp_ready)", "RESP: if (1'b1)", "held reply"),
    "xor_instead_of_add": (3, "tree[2*i] + tree[2*i+1]", "tree[2*i] ^ tree[2*i+1]",
                           "held reply"),
    "store_bad_source": (1, "if (|bad || rsp_code != 0)", "if (rsp_code != 0)",
                         "got 0:0000f00c expected 0:87654321"),
    "clear_fault_bitmap": (1, "rsp_data <= failed & targets;", "rsp_data <= 0;",
                           "got 3:00000000 expected 3:00000001"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def verify_r5():
    manifest = (R5 / "SHA256SUMS").read_text(encoding="ascii").splitlines()
    hashes = {path: h for h, path in (line.split("  ") for line in manifest)}
    paths = [*SOURCES, R5 / "LICENSE", R5 / "NOTICE", R5 / "memory/models/LICENSE",
             R5 / "memory/models/provenance.json"]
    require(len(manifest) == len(hashes) == len(paths) == 13 and len(MODELS) == 3,
            "Incomplete R5 dependency list")
    for path in paths:
        require(hashes[path.relative_to(R5).as_posix()] == sha256(path.read_bytes()).hexdigest(),
                "Changed R5 dependency " + path.name)
    vendor = json.loads((R5 / "memory/models/provenance.json").read_text(encoding="ascii"))
    for name, metadata in vendor["files"].items():
        require(hashes["memory/models/" + name] == metadata["sha256"], "Vendor digest " + name)


def hashes():
    return {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for p in (FABRIC, BENCH, ROOT / "audit.py", R5 / "SHA256SUMS")}


def expected(n):
    # Closed-form signed DOT2 reductions, independent of the testbench loop.
    cols = []
    for c in range(8):
        dot = (24*c - 52) * (n*(n+1)//2) + (48*c - 84)*n
        cols.append([c, f"{dot & 0xffffffff:08x}", struct.pack(">f", -6*(c+1)).hex()])
    multi, full = int(n > 1), int(n == 32)
    return {"columns": cols,
            "counters": dict(islands=n, cores=8*n, calls=127+17*n+2*multi-2*full,
                             faults=6+multi-2*full, stalled=14, partial=multi, resets=3,
                             cycles=818+85*n+5*multi-4*full, region=154, dot2=64*n, bf16=32*n,
                             peak_live=8*n, peak_mac=2*n, concurrent=19)}


def decode(log):
    summaries = [line for line in log.splitlines() if line.startswith("PASS ")]
    columns = [[int(c), a, b] for c, a, b in re.findall(
        r"^COLUMN (\d+) ([0-9a-f]{8}) ([0-9a-f]{8})$", log, re.M)]
    require(len(summaries) == 1 and len(columns) == 8, "Missing test output\n" + log[-1200:])
    return {"columns": columns, "counters": {
        k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", summaries[0])}}


def simulate(folder, n, fabric=FABRIC):
    def run(*cmd):
        return subprocess.run(cmd, cwd=folder, encoding="utf-8", errors="replace", timeout=3600,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    build = run("iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb", f"-Ptb.N={n}",
                "-o", "sim", *SOURCES, fabric, BENCH)
    require(build.returncode == 0, "Icarus build failed\n" + build.stdout[-1200:])
    return run("vvp", "sim")


def negative_controls(folder):
    body = FABRIC.read_text(encoding="ascii")
    mutant = folder / "mutant.v"
    detected = {}
    for name, (n, original, changed, reason) in MUTANTS.items():
        require(body.count(original) == 1, "Mutation drift " + name)
        mutant.write_text(body.replace(original, changed), encoding="ascii")
        sim = simulate(folder, n, mutant)
        require(sim.returncode != 0 and "FATAL:" in sim.stdout and reason in sim.stdout,
                "Unexpected mutant outcome " + name + "\n" + sim.stdout[-1200:])
        detected[name] = reason
    return detected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="replay 8 and 24 cores plus four mutants")
    mode.add_argument("--full", action="store_true", help="replay up to 256 cores plus four mutants")
    args = parser.parse_args()
    verify_r5()
    saved = json.loads((ROOT / "results.json").read_text(encoding="ascii"))
    require(saved == {"source_sha256_lf": hashes(), "cases": {str(n): expected(n) for n in CONFIGS},
                      "negative_controls": {k: v[3] for k, v in MUTANTS.items()}},
            "Captured RTL results, sources or negative controls changed")
    print("PASS R6 RTL archive, 8 / 24 / 64 / 256 cores")
    if args.rtl or args.full:
        with tempfile.TemporaryDirectory(prefix="m12-r6-rtl-") as directory:
            folder = Path(directory)
            for n in (CONFIGS if args.full else CONFIGS[:2]):
                print("Simulating", 8*n, "cores", flush=True)
                sim = simulate(folder, n)
                require(sim.returncode == 0 and decode(sim.stdout) == saved["cases"][str(n)],
                        "Replay mismatch\n" + sim.stdout[-1200:])
            require(negative_controls(folder) == saved["negative_controls"], "Mutant drift")
        print("PASS R6 RTL replay and four negative controls")


if __name__ == "__main__":
    main()
