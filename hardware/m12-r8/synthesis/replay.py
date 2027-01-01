"""Rebuild hierarchical mapping and placement in an empty scratch directory."""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True
from audit import HERE, ROOT, SRAM, digest, dump, inspect, sources, draw, single_script, compare, read


def library_sizes(ihp, cells):
    names = set(cells) - {SRAM}
    lef = (ihp / "sg13g2_stdcell.lef").read_text()
    lef += (ihp / (SRAM + ".lef")).read_text()
    sizes = {name: [round(float(x)*1000), round(float(y)*1000)]
             for name, x, y in re.findall(
                 r"(?ms)^MACRO\s+(\w+)\s+.*?\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)", lef)}
    lib = (ihp / "sg13g2_stdcell_typ_1p20V_25C.lib").read_text()
    area = dict(re.findall(r"cell \((sg13g2_\w+)\)\s*\{\s*area\s*:\s*([\d.]+)", lib))
    return {"size_nm": {k: sizes[k] for k in sorted(cells)},
            "liberty_um2": {k: area[k] for k in sorted(names)}}


def run(args, work, name, env):
    print("Running", name, flush=True)
    with (work / (name + ".log")).open("wb") as log:
        subprocess.run(args, cwd=work, stdout=log, stderr=subprocess.STDOUT, env=env, check=True)


def package(work, ihp):
    out = work / "results"
    out.mkdir(exist_ok=True)
    for name in ["mapped.v", "core.def", "top.def"]:
        (out / (name + ".gz")).write_bytes(gzip.compress((work/name).read_bytes(), 3, mtime=0))
    for name in ["core.lef", "counts.json"]:
        shutil.copyfile(work/name, out/name)
    counts = json.loads((out / "counts.json").read_text())
    dump(out / "areas.json", library_sizes(ihp, counts["design"]["num_cells_by_type"]))
    reports = []
    for name in ["map", "core", "top", "legal", "check"]:
        log = (work / (name + ".log")).read_text()
        lines = list(dict.fromkeys(x.rstrip() for x in log.splitlines() if re.search(
            r"^(Yosys |OpenROAD |Warning:|\[WARNING |\[ERROR |Found and reported |"
            r"\[INFO (?:ODB-0303|PPL-0002|DPL-000[6789]|GPL-1018)\]|"
            r"Placed \d+ core|Total Placement Failures|Diamond Move|legalized HPWL|"
            r"Design area |Top placement checked|   Chip area for |   Area for cell type )", x)))
        reports.append("[" + name + "]\n" + "\n".join(lines))
    (out / "flow.txt").write_text("\n\n".join(reports) + "\n")
    for p in sources():
        if digest(p) != digest(work/p.name):
            raise ValueError(f"{p.name} changed during the run")
    dump(out / "inputs.json", {p.relative_to(ROOT).as_posix(): digest(p) for p in sources()})
    summary, shapes = inspect(out)
    dump(out / "summary.json", summary)
    (out / "floorplan.svg").write_text(draw(summary, shapes))
    dump(out / "hashes.json", {p.name: digest(p) for p in sorted(out.iterdir()) if p.name != "hashes.json"})
    print(json.dumps(summary, indent=2))
    print("Results:", out)


def package_single(work, ihp):
    out = work/"comparison"
    out.mkdir(exist_ok=True)
    if (work/"single.ys").read_text() != single_script():
        raise ValueError("Unexpected single-unit script")
    for p in sources():
        if digest(p) != digest(work/p.name):
            raise ValueError(f"{p.name} changed during the run")
    for name in ["single.ys", "counts.json"]:
        shutil.copyfile(work/name, out/name)
    (out/"mapped.v.gz").write_bytes(gzip.compress((work/"mapped.v").read_bytes(), 3, mtime=0))
    dump(out/"areas.json", library_sizes(ihp, read(out/"counts.json")["design"]["num_cells_by_type"]))
    dump(out/"inputs.json", {p.relative_to(ROOT).as_posix():digest(p) for p in sources()})
    summary = compare(HERE/"results", out, read(HERE/"results"/"summary.json"))
    dump(out/"summary.json", summary)
    dump(out/"hashes.json", {p.name:digest(p) for p in sorted(out.iterdir()) if p.name != "hashes.json"})
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="empty scratch directory")
    parser.add_argument("--ihp", type=Path, required=True, help="six library inputs listed in libraries.json")
    parser.add_argument("--package-only", action="store_true", help="reuse finished logs and DEF in scratch")
    parser.add_argument("--single", action="store_true", help="synthesize PARALLEL=0 and compare with released PARALLEL=1")
    args = parser.parse_args()
    work, ihp = args.work.resolve(), args.ihp.resolve()
    for name, item in json.loads((HERE / "libraries.json").read_text()).items():
        if digest(ihp/name) != item["sha256"]:
            raise ValueError("Library hash mismatch: " + name)
    if not args.package_only:
        work.mkdir(parents=True, exist_ok=True)
        if any(work.iterdir()):
            raise ValueError("Use an empty scratch directory")
        for p in sources():
            shutil.copyfile(p, work/p.name)
        shutil.copyfile(ihp/"sg13g2_stdcell_typ_1p20V_25C.lib", work/"cells.lib")
        env = dict(os.environ, IHP=str(ihp), OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        if args.single:
            (work/"single.ys").write_text(single_script())
            run(["yosys", "-s", "single.ys"], work, "single", env)
        else:
            run(["yosys", "-s", "map.ys"], work, "map", env)
            for stage in ["core", "top", "legal", "check"]:
                run(["openroad", "-no_init", "-threads", "1", "-exit", stage + ".tcl"], work, stage, env)
    (package_single if args.single else package)(work, ihp)


if __name__ == "__main__":
    main()
