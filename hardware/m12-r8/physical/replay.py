"""Replay one routed SG13G2 bank. See README.md for the pinned tools."""
import argparse
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from rails import require

HERE = Path(__file__).resolve().parent
REF = HERE / "evidence"
MEMORY = HERE.parent / "memory"
TYP = "sg13g2_stdcell_typ_1p20V_25C.lib"
CORNERS = ("typ", "slow", "fast")


def platform(kit, fetch):
    if fetch:
        from urllib.request import urlopen
        kit.mkdir(parents=True, exist_ok=False)
    for name, url, expected, size in json.loads((HERE / "sources.json").read_bytes()):
        path = kit / name
        if fetch:
            require(url.startswith("https://raw.githubusercontent.com/") and path.parent == kit, name)
            with urlopen(url, timeout=90) as stream:
                raw = stream.read(size + 1)
            require(len(raw) == size and hashlib.sha256(raw).hexdigest() == expected, name)
            path.write_bytes(raw)
        require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, name)


def reference(name):
    target = REF / name
    if target.is_file():
        return target.read_bytes()
    return gzip.decompress((REF / (name + ".gz")).read_bytes())


def normalize(name, data):
    if name == "routed.spef":
        return re.sub(rb"(?m)^\*DATE .*", b'*DATE "omitted"', data)
    if name == "final.sdc":
        return re.sub(rb"(?m)^# (Mon|Tue|Wed|Thu|Fri|Sat|Sun) .*", b"# Date omitted", data)
    return data


def vectors():
    spec = importlib.util.spec_from_file_location("bank_test", MEMORY / "audit.py")
    bank = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bank)
    bank.sources()
    seq, stats = bank.vectors(1)
    stats["simulator_result"] = f"PASS m12_bank FAIR=1 cycles={stats['cycles']}"
    return seq, stats


def replay(work, kit, stage):
    work.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, I=str(kit), OMP_NUM_THREADS="2", QT_QPA_PLATFORM="offscreen")

    def launch(log, *args):
        with (work / log).open("wb") as stream:
            subprocess.run(args, cwd=work, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)

    def flow(tcl, log=None):
        launch((log or tcl) + ".log", "openroad", "-threads", "2", "-no_init", "-exit", tcl + ".tcl")

    def compare(*names):
        for name in names:
            actual = normalize(name, (work / name).read_bytes())
            require(actual == reference(name), "replay differs: " + name)
            print("Matched", name, flush=True)

    def archived(name):
        (work / name).write_bytes(reference(name))

    for src in (*HERE.glob("*.tcl"), HERE / "build.ys", MEMORY / "m12_bank.v",
                *(MEMORY / "models").glob("*.v")):
        shutil.copyfile(src, work / src.name)
    shutil.copyfile(kit / TYP, work / "cells.lib")
    if stage in ("full", "synth"):
        launch("synth.log", "yosys", "-s", "build.ys")
        compare("mapped.v")
        if stage == "synth":
            return
        for step in ("floor", "place", "route"):
            flow(step)
        compare("routed.def", "routed.v", "final.sdc")
        require((work / "route.drc").stat().st_size == 0, "route markers")
        route = (work / "route.log").read_text()
        for item in ("ROUTED 1", "All shapes on net VDD are connected.", "All shapes on net VSS are connected."):
            require(item in route, item)
    elif stage in ("layout", "extract"):
        archived("routed.def")
        archived("final.sdc")
    elif stage == "gate":
        archived("routed.v")

    if stage in ("full", "extract"):
        flow("reload")
        for kind in ("pin", "net"):
            require(f"Found 0 {kind} violations." in (work / "reload.log").read_text(), kind)
        for corner in CORNERS:
            env["CORNER"] = corner
            flow("corners", corner)
            compare(f"routed-{corner}.rpt", f"sram-routed-{corner}.rpt")
            log = corner + ".log"
            fields = rb"(?m)^(?:Found .+drivers\.|SRAM_OUTS .+|worst slack .+|tns .+|FAILURES .+|ELECTRICAL_BYTES .+|COMPLETE .+)$"
            stats = re.findall(fields, (work / log).read_bytes())
            require(len(stats) == 11 and stats == re.findall(fields, reference(log)), corner)
        compare("routed.spef")

    if stage in ("full", "gate"):
        seq, stats = vectors()
        (work / "vectors.txt").write_bytes(seq)
        tb = (MEMORY / "tb_bank.sv").read_bytes()
        param = b"#(.FAIR(FAIR)) "
        require(tb.count(param) == 1, "testbench instance")
        (work / "tb_gate.sv").write_bytes(tb.replace(param, b""))
        launch("cells.log", "yosys", "-p", "read_liberty -ignore_miss_func cells.lib; write_verilog -noattr cells.v")
        launch("compile.log", "iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb_bank", "-o",
               "sim.vvp", "tb_gate.sv", "routed.v", "cells.v", *sorted(f.name for f in work.glob("RM*.v")))
        launch("gate.log", "vvp", "-N", "sim.vvp", "+cycles=" + str(stats["cycles"]))
        require(stats["simulator_result"] in (work / "gate.log").read_text(), "gate replay")
        print(stats["simulator_result"])

    if stage == "layout":
        from layout import build
        from probe import probe
        from rails import check, pin_library
        require(__debug__, "enable Python assertions for KLayout")
        landing = pin_library(kit)
        result = check((work / "routed.def").read_text(), landing)
        gds = work / "m12_bank.gds"
        info = build(kit, work / "routed.def", gds)
        for name, actual in (("landing", landing), ("connections", result), ("m12_bank", info),
                             ("probe", probe(gds))):
            require(actual == json.loads(reference(name + ".json")), name)
        compare("m12_bank.gds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Download into a new platform directory.")
    parser.add_argument("--stage", choices=("synth", "full", "extract", "gate", "layout"))
    parser.add_argument("--out", type=Path, help="Fresh working directory.")
    args = parser.parse_args()
    base = args.platform.resolve()
    platform(base, args.fetch)
    print("Verified pinned library and platform files.")
    if args.stage:
        require(args.out is not None, "pass --out NEW_DIRECTORY")
        replay(args.out.resolve(), base, args.stage)
