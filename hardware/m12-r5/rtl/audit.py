"""Audit the archived R5 compute test or replay it under Icarus Verilog."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "rtl/results.json"
DISPATCH = "rtl/m12_dispatch.v"
BENCH = "rtl/tests/tb_dispatch.sv"
MODELS = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "memory/models").glob("*.v"))
CLUSTER = ["rtl/m12_bf16_mac.v", "rtl/m12_core.v", "rtl/m12_quad.v",
           "rtl/m12_cluster.v", "memory/m12_sram.v", *MODELS]
SOURCES = [*CLUSTER, DISPATCH, BENCH, "rtl/audit.py"]
CASES = {f"cores{c}_xor{x}": (c, x) for c in (4, 8) for x in (0, 1)}
MUTANTS = {
    "ignore_barrier": ("& ~barrier &", "& 2'b11 &", "barrier or queue ready"),
    "exclude_buffers": ("~(queued |", "~(2'b00 |", "idle accounting"),
    "lose_fault": ("failed <= failed |", "failed <= 2'b00 |", "sticky status"),
    "misroute_borrowed_fault": ("bad & inference", "bad & {CORES{4'h8}}", "sticky status"),
    "prefer_training_always": ("infer_turn <= !infer_turn", "infer_turn <= 0", "placement"),
    "disable_train_borrow": ("train_home : cmd_ready", "train_home : 0", "unused capacity"),
    "disable_infer_borrow": ("infer_home : cmd_ready", "infer_home : 0", "unused capacity"),
    "disable_retry": ("cmd_ready & ~train_first", "cmd_ready & 0", "unused capacity"),
    "stop_at_core_three": ("next_core = c+1", "next_core = (c+1)%4", "placement"),
    "corrupt_payload": ("? payload[159:80]", "? {payload[159:81],~payload[80]}",
                        "packet lost or reordered"),
    "leak_during_reset": ("{2{!reset}}", "2'b11", "reset transfer"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def hashes():
    return {path: sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for path in SOURCES}


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, encoding="utf-8", errors="replace", timeout=90,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def simulate(folder, dispatch, cores, xor):
    build = run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb_dispatch",
                 f"-Ptb_dispatch.CORES={cores}", f"-Ptb_dispatch.XOR_BANK={xor}",
                 "-o", "sim", *(ROOT / path for path in CLUSTER),
                 dispatch, ROOT / BENCH], folder)
    require(build.returncode == 0, "Compilation failed\n" + build.stdout[-1200:])
    return run(["vvp", "sim"], folder)


def live():
    with tempfile.TemporaryDirectory(prefix="m12-r5-rtl-") as directory:
        folder = Path(directory)
        coverage = {}
        for case, (cores, xor) in CASES.items():
            sim = simulate(folder, ROOT / DISPATCH, cores, xor)
            lines = [line for line in sim.stdout.splitlines() if line.startswith("PASS ")]
            require(sim.returncode == 0 and len(lines) == 1, case + "\n" + sim.stdout[-1200:])
            coverage[case] = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", lines[0])}
        mutant = folder / "mutant.v"
        detected = {}
        body = (ROOT / DISPATCH).read_text(encoding="ascii")
        for name, (original, modified, reason) in MUTANTS.items():
            require(body.count(original) == 1, "Mutation drift: " + name)
            mutant.write_text(body.replace(original, modified), encoding="ascii")
            result = simulate(folder, mutant, 8, 0)
            failure = re.search(r"FATAL: .*?: DISPATCH: (.*)", result.stdout)
            require(result.returncode != 0 and failure and failure[1].strip() == reason,
                    "Unexpected mutant outcome: " + name + "\n" + result.stdout[-1200:])
            detected[name] = reason
        return {"source_sha256_lf": hashes(), "coverage": coverage, "negative_controls": detected}


def audit(saved):
    require(len(MODELS) == 3 and saved["source_sha256_lf"] == hashes(), "Source hash mismatch")
    require(saved["negative_controls"] == {k: v[2] for k, v in MUTANTS.items()},
            "Missing negative controls")
    require(saved["coverage"].keys() == CASES.keys(), "Missing or unexpected configuration")
    for case, (cores, xor) in CASES.items():
        c = saved["coverage"][case]
        require(c["accepted"] == c["completed"] + c["flushed"] == 125 + 13*cores
                and c["flushed"] == 4*cores+2 and c["peak"] == 4*cores
                and c["stores"] == c["completed"] - c["errors"]
                and c["errors"] == 3 and c["fault_mask"] == 14 and c["borrowed_faults"] == 1
                and c["ties"] >= 2 and c["cycles"] > c["completed"]
                and all(c[k] > 0 for k in ("train_borrow", "infer_borrow", "dual",
                                          "barrier_stalls", "held_cycles", "other_progress",
                                          "retries", "concurrent_retire", "blocked_ports",
                                          "host_stalls", "refills")), "Missing coverage: " + case)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run iverilog and vvp")
    args = parser.parse_args()
    saved = json.loads(RESULTS.read_text(encoding="ascii"))
    audit(saved)
    if args.rtl:
        require(live() == saved, "RTL replay differs from saved evidence")
    print("PASS R5 compute", "RTL replay" if args.rtl else "archive audit",
          len(CASES), "configurations,", len(MUTANTS), "negative controls")


if __name__ == "__main__":
    main()
