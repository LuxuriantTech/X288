"""Audit an extracted X288 memory study with only CPython. Add --rtl to run HDL simulations."""

from pathlib import Path
import argparse
import hashlib
import csv
import json
import re
import sys
import subprocess
import tempfile
from xml.etree import ElementTree
import ast
from dataclasses import astuple
from mechanical.geometry import test, build, SPECS
from mechanical.view import update
from fpga.verify_lab import verify_saved
import architecture

R = Path(__file__).resolve().parent


def run(*cmd):
    subprocess.run([sys.executable, "-B", *map(str, cmd)], cwd=R, check=True)


def read(p):
    return json.loads((R / p).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest():
    return "".join(
        sha(p) + "  " + p.relative_to(R).as_posix() + "\n"
        for p in sorted(
            (
                p
                for p in R.rglob("*")
                if p.is_file() and p != R / "SHA256SUMS" and "__pycache__" not in p.parts
            ),
            key=lambda p: p.relative_to(R).as_posix(),
        )
    )


def check():
    if not __debug__:
        raise RuntimeError("Run without Python optimization flags")
    assert manifest() == (R / "SHA256SUMS").read_text(encoding="utf-8"), "Archive manifest mismatch"
    for p in R.rglob("*.py"):
        ast.parse(p.read_bytes(), str(p))
    for p in R.rglob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
            if target.startswith("https://"):
                continue
            local = (p.parent / target.split("#")[0]).resolve()
            assert local.is_relative_to(R) and local.exists(), (p, target)
    update(check=True)
    diagram = ElementTree.parse(R / "mechanical/X288-M20-Overview.svg")
    identifiers = [e.attrib["id"] for e in diagram.iter() if "id" in e.attrib]
    assert len(identifiers) == len(set(identifiers))
    assert not diagram.findall(".//{*}script")
    titles = [e.text for e in diagram.iterfind(".//{*}title")]
    for item in build("M20"):
        if item.kind in ("logic","memory"):
            assert sum(t.startswith(item.ref + " ") for t in titles) == 2
    board = verify_saved()
    assert [b["route"]["meets_internal_target"] for b in board["builds"].values()] == [False,False,True]
    assert board["configuration"] == "12x48" and board["io_constraints"] == "none"
    for name in SPECS:
        expected = build(name)
        assert (
            json.loads(json.dumps(test(name, expected))) == read("mechanical/geometry.json")[name]
        )
        assert read("mechanical/step-check.json")[name]["valid_solids"] == len(expected)
        step = (R / "mechanical" / f"X288-{name}-Concept.step").read_bytes()
        assert step.count(b"= MANIFOLD_SOLID_BREP(") == len(expected)
        with (R / "mechanical" / (name + "-zones.csv")).open(encoding="utf-8") as f:
            table = list(csv.reader(f))[1:]
            assert table == [list(map(str, astuple(item))) for item in expected]
    assert read("docs/architecture.json") == architecture.build()
    run("model/memory.py", "--check")
    run("model/test_memory.py")
    rtl = read("rtl/results.json")
    for name, digest in rtl["sha256"].items():
        assert sha(R / "rtl" / name) == digest, name
    assert set(rtl["variants"]) == set(architecture.build()["variants"])
    for row in rtl["variants"].values():
        assert row["generic_count"] == sum(row["generic_cells"].values())
        assert row["completions"] + row["aborts"] == row["commands"]
        assert row["transfers"] == row["reads"] + row["writes"]
    a, b = (read("system/" + f + ".json")["variants"] for f in ("results", "learning"))
    for m, c, l in zip([576, 1280], a, b, strict=True):
        assert c["capacity_gib"] == l["capacity_gib"] == m
        assert c["max_byte_address"] == m * (1 << 30) - 1
        assert c["reads"] + c["writes"] == c["responses"]
        assert sum(c["core" + str(j)] for j in range(4)) == c["responses"]
        assert c["distinct_stack_ids"] == c["stacks_per_quadrant"] * 4 and c["max_bypass"] <= 3
        assert l["training_sse"] == [21504, 4896, 1056, 160, 16, 0, 0]
        assert l["heldout_sse"] == [48704, 11384, 2412, 384, 50, 0, 0]
        assert l["dot_commands"] + l["update_commands"] == l["descriptors"] == 416
    for metric in ("mapped", "transfers"):
        assert board["fast_mapper"][metric] == sum(row[metric] for row in rtl["variants"].values())
    for item, learning in zip(board["link_fit"], b, strict=True):
        assert item["direct_cycles"] == learning["cycles"] and item["capacity_gib"] == learning["capacity_gib"]
    print("Verified manifest, geometry, viewer, placement, model, HDL and three FPGA reports.")


def replay(synth):
    with tempfile.TemporaryDirectory() as folder:
        result = Path(folder) / "replay.json"
        run("rtl/verify.py", "--output", result, *(["--synth"] if synth else []))
        data = read("rtl/results.json")
        actual = json.loads(result.read_bytes())
        assert actual["seed"] == data["seed"] and actual["sha256"] == data["sha256"]
        assert set(actual["variants"]) == set(data["variants"])
        for k, r in data["variants"].items():
            if not synth:
                r.pop("generic_count")
                r.pop("generic_cells")
            assert actual["variants"][k] == r, k
    run("system/run.py", "--check", "system/results.json")
    run("system/learn.py", "--check", "system/learning.json")
    run("fpga/verify_lab.py")
    print("Replayed single-engine, four-engine, learning and lab checks.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rtl", action="store_true")
    p.add_argument("--synth", action="store_true")
    args = p.parse_args()
    check()
    if args.rtl or args.synth:
        replay(args.synth)
