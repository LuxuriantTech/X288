"""Exhaustive mask and horizon checks, plus independently recovered commit traces."""

import sys, json, shutil, tempfile, argparse, subprocess, os
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from replay import check, trials, VOCAB


def pack(ids):
    return sum(int(x) << (18 * i) for i, x in enumerate(ids))


def vectors(f):
    synthetic = real = 0
    rng = Random(1202)

    def write(b, left, guesses, pred, count, error=0):
        print(
            b,
            min(left, 15),
            hex(pack(guesses))[2:],
            hex(pack(pred))[2:],
            count,
            hex(pack(pred[:count]))[2:],
            error,
            file=f,
        )

    for width in (1, 2, 4, 8):
        for left in range(1, 16):
            for mask in range(128):
                pred = [rng.randrange(VOCAB) for _ in range(8)]
                guesses = [
                    p if (1 << j) & mask else (p + 1) % VOCAB for j, p in enumerate(pred[:7])
                ]
                n = min(left, width, next((i + 1 for i in range(7) if not mask & (1 << i)), 8))
                write(width, left, guesses, pred, n)
                synthetic += 1
    faults = 0
    for b in range(16):
        for left in range(16):
            if b not in (1, 2, 4, 8) or left == 0:
                write(b, left, [0] * 7, [1] * 8, 0, 1)
                faults += 1
    data = json.loads((ROOT / "results/run-10101.json").read_bytes())
    for case in data["cases"].values():
        for m in ("v1", "w4reuse"):
            if m not in case["paths"]:
                continue
            item = case["paths"][m]
            for b, left, guess, accepted in trials(case["prefix"], item["ids"], item["trace"]):
                # Later target rows are intentionally unobservable. Poison these inputs.
                pred = accepted + [VOCAB - 1] * (8 - len(accepted))
                write(b, left, guess, pred, len(accepted))
                real += 1
    return dict(masks=synthetic, invalid=faults, replayed=real, total=synthetic + faults + real)


def run(cmd, root):
    flags = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS if os.name == "nt" else 0
    r = subprocess.run(cmd, cwd=root, creationflags=flags, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stdout + r.stderr)
    return r.stdout


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True)
    args.add_argument("--synth", action="store_true")
    a = args.parse_args()
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        for f in ("x288_commit.sv", "tb_commit.sv"):
            shutil.copyfile(ROOT / "rtl" / f, d / f)
        with (d / "vectors.txt").open("w", encoding="ascii") as f:
            report = vectors(f)
        run(
            [
                "iverilog",
                "-Wall",
                "-g2012",
                "-s",
                "tb_commit",
                "-o",
                "sim",
                "x288_commit.sv",
                "tb_commit.sv",
            ],
            d,
        )
        s = run(["vvp", "sim"], d).split()
        check(s[0] == "PASS" and int(s[1]) == report["total"], "Commit simulation")
        if a.synth:
            tool = shutil.which("yosys") or shutil.which("yowasp-yosys")
            if not tool:
                raise RuntimeError("Yosys missing")
            script = (
                "read_verilog -sv x288_commit.sv; synth -top x288_commit -noabc; "
                "check -assert; tee -o stat.json stat -json"
            )
            run([tool, "-q", "-p", script], d)
            info = json.loads((d / "stat.json").read_bytes())["design"]
            report.update(generic_cells=info["num_cells"], cell_types=info["num_cells_by_type"])
    a.out.parent.mkdir(exist_ok=True, parents=True)
    a.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(report)


if __name__ == "__main__":
    main()
