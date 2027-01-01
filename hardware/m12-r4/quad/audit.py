"""Audit the archived quad trace, or replay the RTL and isolated mutations."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "quad/results.json"
SOURCES = ("rtl/m12_bf16_mac.v", "rtl/m12_core.v", "rtl/m12_quad.v",
           "quad/tb_quad.sv", "quad/audit.py")
# Each substitution is confined to a disposable copy. Compilation failures,
# generic crashes and timeouts do not count as successful detections.
MUTATIONS = {
    "truncate_span": ("end_a[16:12]", "end_a[15:12]", "invalid descriptor issued"),
    "allow_dot_relu": ("check_flags[4:2]", "check_flags[4] | check_flags[2]",
                       "invalid descriptor issued"),
    "round_ties_up": ("rsp_rdata[15] && (rsp_rdata[16] || (|rsp_rdata[14:0]))",
                      "rsp_rdata[15]", "group 3 data"),
    "truncate_operand": ("{15'd0,increment}", "16'd0", "group 3 data"),
    "drop_negate": ("bf[15] ^ flags[i][2]", "bf[15]", "group 3 data"),
    "drop_relu": ("clamp ? 0 : core_rsp_data", "core_rsp_data", "group 4 data"),
    "open_negative_zero_gate": ("if (!positive)", "if (rsp_rdata == 0)", "group 4 data"),
    "reject_inexact": ("core_rsp_flags[4:1]", "core_rsp_flags[4:0]", "group 5 codes"),
    "ignore_mem_error": ("if (rsp_error)", "if (1'b0)", "group 8 codes"),
    "overrun_port": ("(!mem_busy || rsp_valid)", "1'b1", "port overrun"),
    "forget_stall": ("mem_hold ? mem_saved", "1'b0 ? mem_saved", "stalled request changed"),
    "drop_completion": ("done_valid[i] && done_ready[i]", "done_valid[i]",
                        "stalled completion changed"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def read(path):
    return (ROOT / path).read_text(encoding="ascii")


def run(argv, folder):
    return subprocess.run(argv, cwd=folder, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)


def simulate(folder, *sources):
    compile_result = run(["iverilog", "-g2012", "-Wall", "-s", "tb_quad", "-o", "sim",
                          *sources, ROOT / SOURCES[3]], folder)
    require(compile_result.returncode == 0, "Compilation failed\n" + compile_result.stdout[-1200:])
    return run(["vvp", "sim"], folder)


def source_hashes():
    return {path: hashlib.sha256(read(path).encode("ascii")).hexdigest() for path in SOURCES}


def coverage(result):
    lines = [line for line in result.stdout.splitlines() if line.startswith("PASS ")]
    require(result.returncode == 0 and len(lines) == 1, "Simulation failed\n" + result.stdout[-1200:])
    return {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", lines[0])}


def synth():
    yosys = shutil.which("yosys") or shutil.which("yowasp-yosys")
    require(yosys, "Install yosys or yowasp-yosys for --synth")
    with tempfile.TemporaryDirectory(prefix="m12-quad-") as directory:
        folder = Path(directory)
        inputs = [Path(src).name for src in SOURCES[:3]]
        for src, name in zip(SOURCES[:3], inputs):
            shutil.copyfile(ROOT / src, folder / name)
        script = ("read_verilog " + " ".join(inputs) +
                  "; synth -top m12_quad -noabc; check -assert; write_verilog -noattr net.v")
        process = run([yosys, "-Q", "-p", script], folder)
        require(process.returncode == 0, "Synthesis failed\n" + process.stdout[-1200:])
        return coverage(simulate(folder, folder / "net.v"))


def live():
    with tempfile.TemporaryDirectory(prefix="m12-quad-") as directory:
        folder = Path(directory)
        core = [ROOT / path for path in SOURCES[:2]]
        counts = coverage(simulate(folder, *core, ROOT / SOURCES[2]))
        mutant = folder / "mutant.v"
        negative = {}
        for name, (original, modified, reason) in MUTATIONS.items():
            body = read(SOURCES[2])
            require(body.count(original) == 1, "Mutation drift: " + name)
            mutant.write_text(body.replace(original, modified), encoding="ascii")
            result = simulate(folder, *core, mutant)
            failure = re.search(r"FATAL: .*?: QUAD: (.*)", result.stdout)
            require(result.returncode != 0 and failure and
                    " ".join(failure[1].split()).startswith(reason),
                    "Unexpected mutant outcome: " + name + "\n" + result.stdout[-1200:])
            negative[name] = reason
        return {"source_sha256_lf": source_hashes(), "coverage": counts,
                "negative_controls": negative}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="replay in Icarus Verilog")
    parser.add_argument("--synth", action="store_true", help="replay a generic Yosys netlist")
    args = parser.parse_args()
    saved = json.loads(RESULTS.read_text(encoding="ascii"))
    require(saved["source_sha256_lf"] == source_hashes(), "Source hash mismatch")
    require(saved["negative_controls"] == {k: v[2] for k, v in MUTATIONS.items()},
            "Missing negative controls")
    counts = saved["coverage"]
    require(counts["descriptors"] == 44 and counts["resets"] == 5 and
            counts["reads"] == 593 and counts["writes"] == 25 and
            0 < counts["refills"] < counts["reads"] and counts["stalls"] > 0 and
            counts["delayed"] > 0 and counts["cycles"] > counts["reads"] + counts["writes"],
            "Unexpected coverage")
    require(saved["generic_netlist_coverage"] == counts, "Archived netlist counters differ")
    if args.synth:
        require(synth() == counts, "Netlist replay differs from archived evidence")
        print("PASS quad generic netlist replay")
    if args.rtl:
        require(live() == {k: v for k, v in saved.items() if k != "generic_netlist_coverage"}, "RTL replay differs from archived evidence")
    print("PASS quad", "RTL replay" if args.rtl else "archive audit",
          counts["descriptors"], "descriptors,", counts["resets"], "resets,",
          len(MUTATIONS), "negative controls")


if __name__ == "__main__":
    main()
