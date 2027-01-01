"""Verify the bundled macro sources and regenerate traces. --rtl also runs Icarus."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from oracle import fairness, require, vectors


HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
RTL = HERE / "m12_sram.v"
FILES = ["RM_IHPSG13_1P_512x32_c2_bm_bist.v", "RM_IHPSG13_1P_512x8_c3_bm_bist.v",
         "RM_IHPSG13_1P_core_behavioral_bm_bist.v"]
REVISION = "e73adb4045731ddec21634146d536380057f6a26"
MUTANTS = {
    "ignore_xor": ("XOR_BANK ? addr", "1'b0 ? addr", "parity cycle 2 "),
    "fixed_priority": ("contenders & above", "contenders", "grant cycle 1028 "),
    "discard_stall": ("saved <= live", "saved <= 33'b0", "reply cycle 1356 "),
    "ignore_parity": ("{|mismatch, q}", "{1'b0, q}", "reply cycle 1355 "),
}


def sources():
    provenance = MODELS / "provenance.json"
    info = json.loads(provenance.read_text(encoding="utf-8"))
    require(info["repository"] == "https://github.com/IHP-GmbH/IHP-Open-PDK" and
            info["revision"] == REVISION, "wrong upstream revision")
    require(set(info["files"]) == set(FILES + ["LICENSE"]), "wrong provenance inventory")
    require(sorted(p.name for p in MODELS.glob("*.v")) == sorted(FILES), "model inventory")
    for name, record in info["files"].items():
        payload = (MODELS / name).read_bytes()
        upstream = "" if name == "LICENSE" else "ihp-sg13g2/libs.ref/sg13g2_sram/verilog/"
        blob = hashlib.sha1(b"blob %d\0" % len(payload) + payload).hexdigest()
        require(record == dict(path=upstream + name, blob_sha1=blob, bytes=len(payload),
                               sha256=hashlib.sha256(payload).hexdigest()), "changed " + name)
    paths = (RTL, HERE / "tb.sv", HERE / "oracle.py", HERE / "audit.py", provenance)
    return {p.relative_to(HERE).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in paths}


def simulate(trace, stats, mutant=None):
    p, x = stats["ports"], stats["xor_bank"]
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        (tmp / "vectors.hex").write_bytes(trace)
        source = RTL
        if mutant:
            old, new, expected = MUTANTS[mutant]
            body = RTL.read_text(encoding="utf-8")
            require(body.count(old) == 1, "mutation anchor " + mutant)
            source = tmp / "mutant.v"
            source.write_text(body.replace(old, new), encoding="utf-8")
        command = ["iverilog", "-g2012", "-Wall", "-DFUNCTIONAL", "-s", "tb",
                   f"-Ptb.PORTS={p}", f"-Ptb.XOR_BANK={x}", "-o", "sim.vvp", str(source),
                   *[str(MODELS / f) for f in FILES], str(HERE / "tb.sv")]
        subprocess.run(command, cwd=tmp, check=True, timeout=90)
        run = subprocess.run(["vvp", "-N", "sim.vvp"], cwd=tmp, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=180)
        if mutant:
            require(run.returncode != 0 and "FATAL:" in run.stdout and expected in run.stdout,
                    f"unexpected mutant result {mutant}: {run.stdout}")
            print("REJECTED", mutant, expected.strip())
        else:
            marker = f"PASS ports={p} xor={x} cycles={stats['cycles']}"
            require(run.returncode == 0 and marker in run.stdout.splitlines(), run.stdout)
            print(marker)


def evidence(rtl=False):
    results = dict(ihp_revision=REVISION, source_sha256=sources(), configurations=[],
                   abstract_fairness={}, rejected_mutants={k: v[2].strip() for k, v in MUTANTS.items()})
    for ports in (5, 9):
        results["abstract_fairness"][str(ports)] = fairness(ports)
        for xor in (0, 1):
            trace, stats = vectors(ports, xor)
            if rtl:
                simulate(trace, stats)
                if ports == 9 and xor == 1:
                    for mutant in MUTANTS:
                        simulate(trace, stats, mutant)
            results["configurations"].append(stats)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="replay simulations and mutations")
    args = parser.parse_args()
    recorded = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    require(evidence(args.rtl) == recorded, "memory evidence mismatch")
    print("PASS memory sources, abstract fairness and four traces" +
          (" with IHP RTL simulation and four negative tests" if args.rtl else " (offline)"))
