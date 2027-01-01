"""M12 R3 archive audit, optional Icarus replay, and zero-delay gate replay."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from oracle import vectors
from scheduler import explore

ROOT = Path(__file__).resolve().parent
SOURCES = ("m12_bf16_mac.v", "m12_core.v", "tb.sv", "oracle.py", "audit.py", "scheduler.py")
R2_LF = "104598741b0e308bd3920ad65ea32b4b9453cc149ab3cd1483b09636a410ddae"
MUTANTS = {
    # Source index, unique substitution, expected failure class.
    "disable_hazard": (1, "&& !conflict", "&& 1'b1", "control"),
    "disable_forwarding": (1, "write_acc && tag3[1:0]==cmd_id", "1'b0", "payload"),
    "pop_while_blocked": (1, "rsp_valid && rsp_ready", "rsp_valid", "payload"),
    "ignore_credit_limit": (1, "outstanding < 6", "outstanding < 7", "control"),
    "ignore_parity": (1, "parity_error[3] ?", "1'b0 ?", "payload"),
    "write_fault_sentinel": (1, "&& !(|status[4:1])", "&& 1'b1", "payload"),
    "unsigned_dot_low": (1, "$signed(cmd_a[7:0]) * $signed(cmd_b[7:0])",
                         "cmd_a[7:0] * cmd_b[7:0]", "payload"),
    "round_half_up": (0, "norm[2] && (norm[3] || (|norm[1:0]))", "norm[2]", "payload"),
    "retain_acc_on_reset": (1, "acc[i] <= 0;", "acc[i] <= acc[i];", "payload"),
}
# First divergence on the frozen trace, indexed from zero.
FIRST_FAILURE = dict(zip(MUTANTS, (6, 18, 728, 729, 178, 90, 158, 38, 6), strict=True))


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(name):
    return (ROOT / name).read_text(encoding="ascii")


def reference():
    data, stats = vectors()
    hashes = {name: sha(read(name).encode("ascii")) for name in SOURCES}
    require(hashes[SOURCES[0]] == R2_LF, "R2 lane differs")
    require(stats["accepted"] == stats["retired"] + stats["flushed"], "lost transactions")
    require(stats["max_issue_run"] >= 256 and stats["max_held_run"] >= 1024
            and stats["max_outstanding"] == 6, "insufficient stress coverage")
    line = "PASS cycles={cycles} accepted={accepted} retired={retired} held={held}".format(**stats)
    return data, {"source_sha256_lf": hashes, "vectors_sha256_lf": sha(data), "scheduler": explore(),
                  "coverage": stats, "simulator_pass_line": line}


def run(args, folder):
    return subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=240)


def simulate(folder, sources, expected, failure=None):
    built = run(["iverilog", "-g2012", "-s", "tb", "-o", "sim", *sources, ROOT/"tb.sv"], folder)
    require(built.returncode == 0, "compile failed\n"+built.stdout[-1800:])
    result = run(["vvp", "sim", "+VECTORS=vectors.txt"], folder)
    if not failure:
        require(result.returncode == 0 and expected in result.stdout.splitlines(),
                "simulation failed\n"+result.stdout[-1800:])
        return
    hit = re.search(r"FATAL: .*?: (control|payload) mismatch cycle=(\d+) ", result.stdout)
    require(result.returncode != 0 and hit and hit[1] == failure,
            "mutant escaped or failed for another reason\n"+result.stdout[-1800:])
    return {"mismatch": hit[1], "cycle": int(hit[2])}


def live(data, ref, gate):
    with tempfile.TemporaryDirectory(prefix="m12core-") as directory:
        folder = Path(directory)
        (folder/"vectors.txt").write_bytes(data)
        expected = ref["simulator_pass_line"]
        if gate:
            netlist, cells = (p.resolve(strict=True) for p in gate)
            simulate(folder, [cells, netlist], expected)
            print("GATE", expected)
            return
        rtl = [ROOT / s for s in SOURCES[:2]]
        simulate(folder, rtl, expected)
        print("RTL", expected)
        controls = {}
        for name, (index, before, after, failure) in MUTANTS.items():
            body = read(SOURCES[index])
            require(body.count(before) == 1, "non-unique mutation "+name)
            files = list(rtl)
            files[index] = folder / "mutated.v"
            files[index].write_text(body.replace(before, after), encoding="ascii")
            controls[name] = simulate(folder, files, expected, failure)
        version = run(["iverilog", "-V"], folder).stdout.splitlines()[0]
        return {**ref, "negative_controls": controls, "iverilog": version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="rerun RTL and all negative controls")
    mode.add_argument("--gate", type=Path, nargs=2, metavar=("NETLIST", "CELLS"),
                      help="simulate a zero-delay gate netlist and cell models")
    parser.add_argument("--vectors", type=Path, help="export the testbench trace")
    parser.add_argument("--record", action="store_true", help="refresh evidence after --rtl")
    args = parser.parse_args()
    if args.record and not args.rtl:
        parser.error("--record requires --rtl")
    data, ref = reference()
    report = ROOT / "results.json"
    if args.record:
        result = live(data, ref, None)
        report.write_bytes((json.dumps(result, indent=2, sort_keys=True)+"\n").encode("ascii"))
    saved = json.loads(read("results.json"))
    require(all(saved.get(k) == v for k, v in ref.items()), "saved evidence differs from oracle or source")
    require(saved["iverilog"].startswith("Icarus Verilog version "), "missing tool identity")
    controls = saved["negative_controls"]
    require(controls.keys() == MUTANTS.keys(), "control list changed")
    for name, item in controls.items():
        require(item["mismatch"] == MUTANTS[name][3] and item["cycle"] == FIRST_FAILURE[name],
                "invalid saved control "+name)
    if args.vectors:
        args.vectors.write_bytes(data)
    if args.rtl and not args.record:
        replay = live(data, ref, None)
        require(replay["negative_controls"] == controls, "negative-control failure location changed")
    if args.gate:
        live(data, ref, args.gate)
    print("PASS M12 R3 core archive,", ref["coverage"]["retired"], "responses,",
          len(controls), "negative controls")


if __name__ == "__main__":
    main()
