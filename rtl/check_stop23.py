"""CPU-only simulation of an EOS-aware selection block using saved token traces."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import tempfile

from cache23 import MODELS
from rtl.check_commit import pack, run
from trace23 import EOS, _proposals, verify as replay

ROOT = Path(__file__).resolve().parents[1]
RTL = ROOT / "rtl"
SOURCES = ("x288_commit.sv", "x288_stop_commit.sv", "tb_stop23.sv", "prove_stop23.sv")


def vectors(file=None):
    digest = sha256()

    def emit(width, left, enabled, guesses, pred, n, fault=False):
        stop = int(enabled and any(v in EOS for v in pred[:n]))
        text = (
            f"{width} {min(left, 15)} {int(enabled)} {pack(guesses):x} {pack(pred):x} "
            f"{n} {pack(pred[:n]):x} {stop} {int(fault)}\n"
        ).encode("ascii")
        digest.update(text)
        if file is not None:
            file.write(text)

    # Exhaust binary match patterns independently from token values.
    tests = 0
    faults = 0
    for width in (1, 2, 4, 8):
        for left in range(1, 16):
            for mask in range(128):
                match = next((i + 1 for i in range(7) if not mask & (1 << i)), 8)
                for placement in range(18):
                    pred = list(range(1, 9))
                    if placement < 16:
                        pred[placement // 2] = (151643, 151645)[placement % 2]
                    if placement == 17:
                        pred = [151643, 2, 151645, 4, 151643, 6, 7, 151645]
                    guesses = [v if mask & (1 << i) else v + 1 for i, v in enumerate(pred[:7])]
                    n = min(width, left, match, placement // 2 + 1 if placement < 16 else 8)
                    emit(width, left, placement != 17, guesses, pred, n)
                    tests += 1
                # Two end markers test priority when both may be on the accepted path.
                pred = [2, 151645, 4, 5, 151643, 6, 7, 8]
                guesses = [v if mask & (1 << i) else v + 1 for i, v in enumerate(pred[:7])]
                emit(width, left, True, guesses, pred, min(width, left, match, 2))
                tests += 1
    for width in range(16):
        for left in range(16):
            if width not in (1, 2, 4, 8) or left == 0:
                emit(width, left, True, [0] * 7, [151643] * 8, 0, True)
                faults += 1

    # Replay just the first nova window of each size. Non-emitted target lanes
    # are unknown and intentionally filled with a valid dummy token.
    counts = {}
    for size in MODELS:
        data = json.loads((ROOT / f"results/traffic23-{size}.json").read_bytes())
        window = next(w for w in data["windows"] if w["method"] == "nova")
        count = 0
        for key, row in zip(window["order"], window["responses"], strict=True):
            ids = row["ids"]
            prefix = data["prefixes"][key]
            replay(prefix, ids, row["trace"], "nova")
            pos = 1
            for width, n, _ in row["trace"]:
                _, guesses, _ = _proposals(prefix + ids[:pos], width, "nova")
                pred = ids[pos : pos + n] + [151935] * (8 - n)
                emit(width, data["limit"] - pos, True, guesses, pred, n)
                pos += n
                count += 1
        counts[size] = count
    return dict(
        patterns=tests,
        invalid=faults,
        replayed=counts,
        total=tests + faults + sum(counts.values()),
        vectors_sha256=digest.hexdigest(),
        sources={p: sha256((RTL / p).read_bytes()).hexdigest() for p in SOURCES},
    )


def verify(report):
    if report["vectors"] != vectors() or report["passed"] != report["vectors"]["total"]:
        raise ValueError("Unexpected RTL vector record")
    if "synthesis" in report:
        s = report["synthesis"]
        if report["property"] != "all binary inputs, ok == 1":
            raise ValueError("Unexpected selector property")
        if s["generic_cells"] <= 0 or sum(s["types"].values()) != s["generic_cells"]:
            raise ValueError("Invalid generic cell record")
        if any("DFF" in k or "LATCH" in k for k in s["types"]):
            raise ValueError("Unexpected state in combinational block")
    return report["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--synth", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        for f in SOURCES:
            shutil.copyfile(RTL / f, d / f)
        with (d / "vectors.txt").open("wb") as file:
            records = vectors(file)
        print("Simulation vectors", records["total"], flush=True)
        run(["iverilog", "-Wall", "-g2012", "-s", "tb_stop23", "-o", "sim", *SOURCES], d)
        status = run(["vvp", "sim"], d).split()
        if len(status) < 2 or status[0] != "PASS" or int(status[1]) != records["total"]:
            raise ValueError("Selection simulation failed")
        result = dict(vectors=records, passed=records["total"])
        print("PASS", result["passed"], flush=True)
        if args.synth:
            tool = shutil.which("yosys") or shutil.which("yowasp-yosys")
            if not tool:
                raise RuntimeError("Missing Yosys")
            script = (
                "read_verilog -sv x288_commit.sv x288_stop_commit.sv; "
                "synth -flatten -top x288_stop_commit -noabc; "
                "check -assert; tee -o stat.json stat -json"
            )
            run([tool, "-q", "-p", script], d)
            info = json.loads((d / "stat.json").read_bytes())["design"]
            types = dict(info["num_cells_by_type"])
            # Yosys can retain a hierarchy marker after flattening. It is not a gate.
            markers = types.pop("$scopeinfo", 0)
            result["synthesis"] = dict(
                generic_cells=info["num_cells"] - markers, types=types, scope_markers=markers
            )
            print(result["synthesis"])
            prove = (
                "read_verilog -sv x288_commit.sv x288_stop_commit.sv prove_stop23.sv; "
                "prep -top prove_stop23 -flatten; check -assert; "
                "sat -verify -set-def-inputs -prove ok 1 -timeout 60"
            )
            log = run([tool, "-p", prove], d)
            if "SAT proof finished - no model found: SUCCESS!" not in log:
                raise RuntimeError("Missing affirmative proof result: " + log[-600:])
            result["property"] = "all binary inputs, ok == 1"
            print("Selector equivalence verified")
        verify(result)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
