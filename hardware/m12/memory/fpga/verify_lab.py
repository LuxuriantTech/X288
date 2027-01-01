"""Replay the three small lab designs. No programmer or bitstream is used."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

F = Path(__file__).resolve().parent
R = F.parent
CONFIGS = ("direct", "reciprocal", "staged")
PART = ["--85k", "--package", "CABGA381", "--speed", "8"]
GOAL, SEED = 50, 288


def require(condition, message):
    if not condition:
        raise ValueError(message)


def execute(cmd, w, timing=False):
    p = subprocess.run(cmd, cwd=w, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       text=True, errors="replace", timeout=900)
    if timing and p.returncode == 1 and (w / "report.json").is_file():
        errors = [line for line in p.stdout.splitlines() if line.startswith("ERROR:")]
        if len(errors) == 1 and "Max frequency" in errors[0] and "(FAIL at" in errors[0]:
            return p.stdout, p.returncode
    if p.returncode:
        raise RuntimeError(p.stdout[-1800:])
    return p.stdout, 0


def load(path):
    return json.loads(path.read_bytes())


def source_set(w, name):
    sources = [R / "rtl/x288_hbm_map.sv" if name == "direct" else F / "x288_hbm_map_fast.sv",
               R / "rtl/x288_vector.sv", R / "system/x288_cluster.sv"]
    if name == "staged":
        sources.append(F / "x288_staged.sv")
    sources.append(F / "x288_lab.sv")
    for p in sources:
        data = p.read_bytes()
        if name == "staged" and p.name == "x288_lab.sv":
            require(data.count(b"x288_cluster #(") == 1, "unexpected instance")
            data = data.replace(b"x288_cluster #(", b"x288_staged #(")
        (w / p.name).write_bytes(data)
    return [p.name for p in sources]


def digests(w, sources):
    return {p: hashlib.sha256((w / p).read_bytes()).hexdigest() for p in sources}


def bench(w, sources):
    result = {}
    for stacks, density in ((3, 48), (5, 64)):
        execute(["iverilog", "-g2012", "-Wall", "-s", "tb_lab",
                 f"-Ptb_lab.S={stacks}", f"-Ptb_lab.C={density}", "-o", "test.vvp",
                 *sources, str(F / "tb_lab.sv")], w)
        text, _ = execute(["vvp", "test.vvp"], w)
        m = re.fullmatch(r"PASS stacks=(\d+) checks=(\d+) wait_cycles=(\d+)", text.splitlines()[0])
        require(m and int(m[1]) == 4 * stacks and int(m[2]) == 108 + 16 * stacks, text)
        result[f"{4*stacks}x{density}"] = {"checks": int(m[2]), "wait_cycles": int(m[3])}
    return result


def compare_map(w):
    # Retain exactly the same reference testbench, randomized vectors and CPU oracle.
    rtl = R / "rtl"
    for filename in ("x288_vector.sv", "tb_vector.sv", "verify.py"):
        shutil.copyfile(rtl / filename, w / filename)
    shutil.copyfile(F / "x288_hbm_map_fast.sv", w / "x288_hbm_map.sv")
    execute([sys.executable, "-B", "verify.py", "--output", "new.json"], w)
    expected, actual = load(rtl / "results.json"), load(w / "new.json")
    for row in expected["variants"].values():
        del row["generic_count"], row["generic_cells"]
    for key in ("seed", "variants"):
        require(expected[key] == actual[key], "reciprocal mapper mismatch in " + key)
    return {k: sum(row[k] for row in actual["variants"].values()) for k in ("mapped", "transfers")}


def compare_learning(w):
    # Reuse the full-width external-memory test with the two extra link stages.
    rtl, system = w / "rtl", w / "system"
    rtl.mkdir()
    system.mkdir()
    shutil.copyfile(F / "x288_hbm_map_fast.sv", rtl / "x288_hbm_map.sv")
    shutil.copyfile(R / "rtl/x288_vector.sv", rtl / "x288_vector.sv")
    for filename in ("run.py", "learn.py"):
        shutil.copyfile(R / "system" / filename, system / filename)
    (system / "x288_cluster.sv").write_bytes((R / "system/x288_cluster.sv").read_bytes()
                                             + b"\n" + (F / "x288_staged.sv").read_bytes())
    raw = (R / "system/tb_learn.sv").read_bytes()
    require(raw.count(b"x288_cluster #(") == 1 and b"dut.ask" in raw, "bench changed")
    (system / "tb_learn.sv").write_bytes(raw.replace(b"x288_cluster #(", b"x288_staged #(")
                                        .replace(b"dut.ask", b"dut.cluster.ask"))
    execute([sys.executable, "-B", "system/learn.py", "--out", "fit.json"], w)
    expected, actual = load(R / "system/learning.json"), load(w / "fit.json")
    cycles = []
    for old, new in zip(expected["variants"], actual["variants"], strict=True):
        cycles.append({"capacity_gib": new["capacity_gib"], "direct_cycles": old["cycles"],
                       "staged_cycles": new["cycles"]})
        for row in (old, new):
            del row["cycles"], row["contested_grants"]
    require(expected == actual, "staged fit disagrees with reference")
    return cycles


def routed(data):
    require(len(data["fmax"]) == 1, "expected one clock domain")
    clock, = data["fmax"].values()
    mhz = clock["achieved"]
    require(clock["constraint"] == GOAL and mhz > 0, "missing or different timing objective")
    path = data["critical_paths"][0]["path"]
    delay = sum(edge["delay"] for edge in path)
    require(abs(mhz * delay - 1000) < 0.1, "period and critical path differ")
    return dict(estimated_mhz=round(mhz, 4), meets_internal_target=mhz >= GOAL,
                critical_path_ns=round(delay, 3), start=path[0]["from"]["cell"],
                end=path[-1]["to"]["cell"],
                used={k: v["used"] for k, v in data["utilization"].items() if v["used"]})


def tool(name):
    for exe in (name, "yowasp-" + name):
        if shutil.which(exe):
            return exe
    raise RuntimeError(f"Missing {name} or its YoWASP distribution")


def place_route(w, sources):
    script = ("read_verilog -sv " + " ".join(sources)
              + "; synth_ecp5 -top x288_lab -json lab.json; check -assert; stat")
    execute([tool("yosys"), "-p", script], w)
    log, rc = execute([tool("nextpnr-ecp5"), *PART, "--json", "lab.json",
                       "--seed", str(SEED), "--freq", str(GOAL),
                       "--report", "report.json", "--lpf-allow-unconstrained"], w, True)
    row = routed(load(w / "report.json"))
    require("Program finished normally" in log and (rc == 0) == row["meets_internal_target"],
            "incomplete route or inconsistent exit status")
    return row


def verify_saved():
    results = load(F / "results.json")
    require((results["device_options"], results["seed"], results["target_mhz"]) ==
            (PART, SEED, GOAL), "device mismatch")
    require(list(results["builds"]) == list(CONFIGS), "missing build")
    for name in CONFIGS:
        row = results["builds"][name]
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            require(row["sha256"] == digests(w, source_set(w, name)), name + " sources changed")
        require(routed(load(F / (name + "-route.json"))) == row["route"], name + " timing changed")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", action="store_true", help="repeat synthesis and placement")
    args = parser.parse_args()
    saved = verify_saved()
    with tempfile.TemporaryDirectory() as tmp:
        require(compare_map(Path(tmp)) == saved["fast_mapper"], "changed vectors")
        require(compare_learning(Path(tmp)) == saved["link_fit"], "changed fit")
    print("Verified the reciprocal mapper and staged weight updates.")
    for name in CONFIGS:
        row = saved["builds"][name]
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            sources = source_set(w, name)
            host = bench(w, sources)
            require(host == row["host"], "host trace mismatch " + name)
            print(name, host, flush=True)
            if args.route:
                fresh = place_route(w, sources)
                print(name, fresh, flush=True)
                require(fresh == row["route"], "route differs, check toolchain, seed and paths")


if __name__ == "__main__":
    main()
