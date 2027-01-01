"""Check the dispatch archive or replay its real-cluster directed test."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "dispatch/results.json"
CLUSTER = ["rtl/m12_bf16_mac.v", "rtl/m12_core.v", "rtl/m12_quad.v",
           "rtl/m12_sram.v", "rtl/m12_cluster.v"]
DISPATCH = "dispatch/m12_dispatch.v"
BENCH = "dispatch/tb_dispatch.sv"
SOURCES = CLUSTER + [DISPATCH, BENCH, "dispatch/audit.py"]
MUTANTS = {
    "ignore_barrier": ("& ~barrier &", "& 2'b11 &", "barrier or queue ready"),
    "exclude_buffers": ("~(queued |", "~(2'b00 |", "idle accounting"),
    "lose_fault": ("failed <= failed |", "failed <= 2'b00 |", "sticky status"),
    "prefer_training_always": ("infer_turn <= !infer_turn", "infer_turn <= 0",
                               "last-slot fairness"),
    "disable_train_borrow": ("train_home : cmd_ready", "train_home : 16'd0",
                             "unused capacity"),
    "disable_infer_borrow": ("infer_home : cmd_ready", "infer_home : 16'd0",
                             "unused capacity"),
    "skip_core_rotation": ("train_rr <= next_core(train_grant)", "train_rr <= 0",
                           "training round robin"),
    "corrupt_payload": ("? payload[159:80]", "? {payload[159:81],~payload[80]}",
                            "packet lost or reordered"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return (ROOT / path).read_text(encoding="ascii")


def hashes():
    return {path: sha256(read(path).encode("ascii")).hexdigest() for path in SOURCES}


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, encoding="utf-8", errors="replace", timeout=60,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def simulate(folder, dispatch):
    build = run(["iverilog", "-g2012", "-Wall", "-s", "tb_dispatch", "-o", "sim",
                 *(ROOT / path for path in CLUSTER), dispatch, ROOT / BENCH], folder)
    require(build.returncode == 0, "Compilation failed\n" + build.stdout[-1200:])
    return run(["vvp", "sim"], folder)


def live():
    with tempfile.TemporaryDirectory(prefix="m12-dispatch-") as directory:
        folder = Path(directory)
        sim = simulate(folder, ROOT / DISPATCH)
        lines = [line for line in sim.stdout.splitlines() if line.startswith("PASS ")]
        require(sim.returncode == 0 and len(lines) == 1, "RTL failed\n" + sim.stdout[-1200:])
        counts = {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", lines[0])}
        mutant = folder / "mutant.v"
        detected = {}
        for name, (original, modified, reason) in MUTANTS.items():
            body = read(DISPATCH)
            require(body.count(original) == 1, "Mutation drift: " + name)
            mutant.write_text(body.replace(original, modified), encoding="ascii")
            result = simulate(folder, mutant)
            failure = re.search(r"FATAL: .*?: DISPATCH: (.*)", result.stdout)
            require(result.returncode != 0 and failure and failure[1].strip() == reason,
                    "Unexpected mutant outcome: " + name + "\n" + result.stdout[-1200:])
            detected[name] = reason
        return {"source_sha256_lf": hashes(), "coverage": counts, "negative_controls": detected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run Icarus Verilog and vvp")
    args = parser.parse_args()
    saved = json.loads(RESULTS.read_text(encoding="ascii"))
    require(saved["source_sha256_lf"] == hashes(), "Source hash mismatch")
    require(saved["negative_controls"] == {k: v[2] for k, v in MUTANTS.items()},
            "Missing negative controls")
    c = saved["coverage"]
    require(c["accepted"] == c["completed"] + c["flushed"] == 136 and c["flushed"] == 18
            and c["errors"] == 2 and c["ties"] >= 2 and c["cycles"] > c["completed"]
            and all(c[k] > 0 for k in ("train_borrow", "infer_borrow", "dual",
                                      "barrier_stalls", "held_cycles", "other_progress")),
            "Missing coverage")
    if args.rtl:
        require(live() == saved, "RTL replay differs from saved evidence")
    print("PASS dispatch", "RTL replay" if args.rtl else "archive audit",
          c["accepted"], "accepted,", c["completed"], "completed,", c["flushed"],
          "flushed,", len(MUTANTS), "negative controls")


if __name__ == "__main__":
    main()
