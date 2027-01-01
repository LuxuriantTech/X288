"""Rebuild SRAM traces, verify recorded evidence and optionally replay tools."""
import argparse
from functools import cache
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from oracle import PORTS, RANDOM_CYCLES, SEED, require, vectors

HERE = Path(__file__).resolve().parent
TOP = HERE.parent
RTL = TOP / "rtl/m12_sram.v"
SOURCES = [RTL, HERE / "tb.sv", HERE / "oracle.py", HERE / "audit.py"]
MAPS = ("low", "xor")
PARAMETERS = dict(SIZE=1024, WIDTH=33, ABITS=10, RD_PORTS=1, WR_PORTS=1,
                  RD_CLK_ENABLE=1, WR_CLK_ENABLE=1, RD_CLK_POLARITY=1, WR_CLK_POLARITY=1)
# Substitution, mapping, failure class and first divergent cycle (zero-based).
MUTANTS = {
    "fixed_priority": ("contenders & above", "contenders", 0, "grant", 268),
    "overwrite_stall": ("(~rsp_valid | rsp_ready)", "5'b11111", 0, "grant", 5),
    "no_turnover": ("(~rsp_valid | rsp_ready)", "(~rsp_valid)", 0, "grant", 5),
    "retain_reply_reset": ("held <= rsp_valid[p]", "held <= (held || fresh)", 0, "valid", 3),
    "discard_stall_data": ("saved <= live", "saved <= 33'b0", 0, "data", 5),
    "alias_write_rows": ("mem[row] <=", "mem[row & 10'h1ff] <=", 0, "data", 2116),
    "ignore_parity": ("{^q, q[31:0]}", "{1'b0, q[31:0]}", 0, "error", 3141),
    "bad_store_ack": ("q[31:0]} : 33'b0", "q[31:0]} : 33'b1", 0, "data", 5),
    "ignore_xor": ("XOR_BANK ? addr", "1'b0 ? addr", 1, "grant", 263),
}


@cache
def worst(pointer, target):
    """Maximum bypasses in the abstract policy over arbitrary competing subsets."""
    bypasses = 0
    for mask in range(32):
        if mask & (1 << target):
            winner = next((pointer+i) % 5 for i in PORTS if mask & (1 << ((pointer+i) % 5)))
            if winner != target:
                successor = (winner+1) % 5
                require((target-successor) % 5 < (target-pointer) % 5, "rotation lost progress")
                bypasses = max(bypasses, 1 + worst(successor, target))
    return bypasses


def command(folder, *args):
    return subprocess.run(args, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=120)


def checked(folder, *args):
    r = command(folder, *args)
    require(r.returncode == 0, f"{args[0]} failed\n{r.stdout[-1800:]}")
    return r.stdout


def simulate(folder, mode, trace, body, expected=None):
    (folder / "vectors.txt").write_bytes(trace)
    (folder / RTL.name).write_bytes(body.encode("ascii"))
    checked(folder, "iverilog", "-g2012", "-s", "tb", f"-Ptb.XOR_BANK={mode}",
            "-o", "sim", RTL.name, "tb.sv")
    r = command(folder, "vvp", "sim")
    if expected is not None:
        require(r.returncode == 0 and expected in r.stdout.splitlines(), r.stdout[-1600:])
        print(MAPS[mode], expected)
        return
    hit = re.search(r"FATAL: .*?: (grant|valid|error|data) mismatch cycle=(\d+) ", r.stdout)
    require(r.returncode != 0 and hit, "mutant escaped or failed unexpectedly\n"+r.stdout[-1600:])
    return hit[1], int(hit[2])


def synth(folder, mode):
    # -full removes don't-care logic on the write address during reads.
    tool = shutil.which("yosys") or shutil.which("yowasp-yosys")
    require(tool, "install yosys or yowasp-yosys for --synth")
    (folder / RTL.name).write_bytes(RTL.read_bytes())
    script = (f"read_verilog {RTL.name}; chparam -set XOR_BANK {mode} m12_sram; "
              "hierarchy -top m12_sram; proc; opt -full; memory -nomap; opt -full; "
              "check -assert; stat; write_json design.json")
    log = checked(folder, tool, "-Q", "-p", script)
    identity = re.search(r"^Yosys [^\s]+", log, re.M)
    require(identity, "missing Yosys version")
    design = json.loads((folder / "design.json").read_bytes())["modules"]["m12_sram"]
    cells = design["cells"].values()
    banks = [c for c in cells if c["type"] == "$mem_v2"]
    require(len(banks) == 4, "expected four memories")
    drivers = {tuple(c["connections"]["Y"]): c for c in cells if "Y" in c["connections"]}
    for bank in banks:
        params = bank["parameters"]
        pins = bank["connections"]
        require(all(int(params[k], 2) == v for k, v in PARAMETERS.items()), "bad memory geometry")
        require(pins["RD_CLK"] == pins["WR_CLK"] == design["ports"]["clk"]["bits"], "bad clock")
        require(pins["RD_ADDR"] == pins["WR_ADDR"], "distinct addresses")
        require(len(set(pins["WR_EN"])) == 1, "partial write")
        # Inspect the optimized netlist's enable cone, not just RTL signal names.
        gate = drivers[tuple(pins["RD_EN"])]
        require(gate["type"] in ("$logic_and", "$and"), "unexpected read gating")
        operands = [drivers[tuple(gate["connections"][k])] for k in ("A", "B")]
        require(any(c["type"] in ("$logic_not", "$not") and
                    c["connections"]["A"] == pins["WR_EN"][:1] for c in operands),
                "read enable must include inverted store enable")
    print(MAPS[mode], identity[0], "PASS 4 x 1024 x 33 synchronous shared-address banks")
    return identity[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run Icarus and negative controls")
    parser.add_argument("--synth", action="store_true", help="inspect optimized Yosys memories")
    parser.add_argument("--record", action="store_true", help="update results after both tool checks")
    args = parser.parse_args()
    if args.record and not (args.rtl and args.synth):
        parser.error("--record requires --rtl --synth")
    digest = lambda data: hashlib.sha256(data).hexdigest()
    hashes = {p.relative_to(TOP).as_posix(): digest(p.read_text(encoding="ascii").encode("ascii"))
              for p in SOURCES}
    limit = max(worst(ptr, target) for ptr in PORTS for target in PORTS)
    require(limit == 4, "unexpected service bound")
    report = {"source_sha256_lf": hashes, "random_seed": SEED, "random_cycles": RANDOM_CYCLES,
              "policy_max_bypasses": limit, "maps": {}, "negative_controls": {},
              "synthesis_both_maps": {"banks": 4, "per_bank": PARAMETERS,
                                      "same_address": True, "mutually_exclusive_enables": True}}
    traces = []
    for mode, name in enumerate(MAPS):
        trace, stats = vectors(mode)
        traces.append(trace)
        report["maps"][name] = {
            "vectors_sha256_lf": digest(trace), "coverage": stats,
            "pass_line": "PASS cycles={cycles} accepted={accepted} retired={retired}".format(**stats)}
    body = RTL.read_text(encoding="ascii")
    for name, (old, new, mode, kind, cycle) in MUTANTS.items():
        require(body.count(old) == 1 and old != new, f"invalid mutation {name}")
        report["negative_controls"][name] = {"map": MAPS[mode], "mismatch": kind, "cycle": cycle}
    versions = {}
    if args.rtl or args.synth:
        with tempfile.TemporaryDirectory(prefix="m12sram-") as directory:
            folder = Path(directory)
            if args.rtl:
                shutil.copyfile(HERE / "tb.sv", folder / "tb.sv")
                versions["iverilog"] = checked(folder, "iverilog", "-V").splitlines()[0]
                for mode, name in enumerate(MAPS):
                    simulate(folder, mode, traces[mode], body, report["maps"][name]["pass_line"])
                for name, (old, new, mode, kind, cycle) in MUTANTS.items():
                    hit = simulate(folder, mode, traces[mode], body.replace(old, new))
                    require(hit == (kind, cycle), f"unexpected divergence for {name}: {hit}")
                print("PASS negative controls", len(MUTANTS))
            if args.synth:
                for mode in range(2):
                    versions["yosys"] = synth(folder, mode)
    path = HERE / "results.json"
    if args.record:
        path.write_bytes((json.dumps(dict(report, tools=versions), indent=2, sort_keys=True)+"\n").encode())
    saved = json.loads(path.read_bytes())
    tools = saved.pop("tools")
    require(tools["iverilog"].startswith("Icarus Verilog version ") and
            tools["yosys"].startswith("Yosys "), "missing tool identities")
    require(report == saved, "stale SRAM evidence")
    print("SRAM archive matches sources, traces, arbitration bound and expected controls")


if __name__ == "__main__":
    main()
