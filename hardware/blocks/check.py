# SPDX-License-Identifier: Apache-2.0
"""Offline SystemVerilog parse and bounded elaboration checks for exploratory RTL."""

import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
TOPS = """
ar0 att_pe att_products attention_value bridge dispatch8 dot128 dot128_dual
dot128_recombine endpoint fp4_dot16 fp4_dot16_short fp4_lane fp4_scale head128
kv_code_rne kv_decode kv_encode kv_encode8 kv_lane kv_pack kv_queue kv_scale_rne
kv_share kv_unpack kvstream measured_lane negexp panel_addr replay4 replay4_wide
replay_front replay_front_wide row_receiver row_sender softmax16 value_lane
x288_combine x288_island xadd xadd_pipe xcluster xmul xpe xpe_replay
xsram xsram_direct xsram_wide
""".split()
SMALL = {"xcluster", "replay4", "replay4_wide", "replay_front", "replay_front_wide",
         "x288_island"}


def check_derived_files():
    # The bridge's two-row interface was originally materialized at build time.
    src = (ROOT / "replay4/front/front.sv").read_text(encoding="ascii")
    for before, after in (
        ("module replay_front #", "module replay_front_wide #"),
        ("[D*32-1:0] out_data", "[D*64-1:0] out_data"),
        ("[D-1:0] out_keep", "[D*2-1:0] out_keep"),
        ("replay4 #(.D(D)) array_core", "replay4_wide #(.D(D),.ROWS(2)) array_core"),
    ):
        if src.count(before) != 1:
            raise ValueError(f"Unexpected replay front end near {before!r}")
        src = src.replace(before, after)
    if src != (ROOT / "replay4/front/front_wide.sv").read_text(encoding="ascii"):
        raise ValueError("The bridge front end diverged from the two-row specialization")
    # The Q1.30 lookup stores a knot and the difference to the next knot.
    knots = [round(2 ** (30 - i / 32)) for i in range(33)]
    expected = [f"5'd{i}: segment = {{31'd{knots[i]},25'd{knots[i]-knots[i+1]}}};"
                for i in range(32)]
    lines = (ROOT / "softmax/segments.svh").read_text(encoding="ascii").splitlines()
    if [line.strip() for line in lines] != expected:
        raise ValueError("Unexpected negative-exponential lookup table")


def checks():
    for top in TOPS:
        yield top, None, ()
    yield "xcluster", None, ("-DX288_DIRECT",)
    yield "replay4_wide", None, ("-Preplay4_wide.ROWS=2",)
    yield "ar0", None, ("-Par0.BROADCAST=1",)
    for width in (1, 2):
        yield "att_pe", None, (f"-Patt_pe.LANES={width}",)
    for define in ((), ("-DSHORT",), ("-DLANE",)):
        yield "window", "place/window.sv", define
    for wrapper in ("place/pe_window.sv", "place/pe_retimed.sv"):
        yield "window", wrapper, ()


def main():
    compiler = shutil.which("iverilog")
    if compiler is None:
        raise SystemExit("Install Icarus Verilog and put iverilog on PATH.")
    check_derived_files()
    sources = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.sv")
                     if p.parent != ROOT / "place")
    modules = [name for src in sources
               for name in re.findall(r"^\s*module\s+(\w+)",
                                      (ROOT / src).read_text(encoding="ascii"), re.M)]
    if sorted(modules) != sorted(TOPS):
        raise ValueError("The elaboration list does not match the non-placement modules")
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS
    total = warnings = 0
    for top, wrapper, opts in checks():
        args = [compiler, "-g2012", "-Wall", "-tnull", "-Isoftmax", "-s", top, *opts]
        if top in SMALL:
            args.append(f"-P{top}.D=2")
        if top == "x288_island":
            args.append("-Px288_island.LANES=2")
        if wrapper:
            args.append(wrapper)
        proc = subprocess.run([*args, *sources], cwd=ROOT, creationflags=flags,
                              text=True, capture_output=True, timeout=90)
        diagnostics = (proc.stdout + proc.stderr).strip()
        if diagnostics:
            print(diagnostics)
        if proc.returncode:
            raise SystemExit(f"Elaboration failed for {top} {wrapper or ''} {opts}")
        warnings += diagnostics.lower().count("warning:")
        total += 1
        print("PASS", wrapper or top, *opts)
    print(f"Passed {total} elaborations, {warnings} compiler warnings")


if __name__ == "__main__":
    main()
