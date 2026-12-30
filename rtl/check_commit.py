"""Exhaustive mask and horizon checks, plus independently recovered commit traces."""

from hashlib import sha256
import json, shutil, tempfile, argparse, subprocess, os
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[1]
VOCAB = 151936
VECTORS_SHA256 = "553920f540020aeff2e992fe2b0b4c94ad57eb259a270d6f063e913cd4b399cf"


def pack(ids):
    return sum(int(x) << (18 * i) for i, x in enumerate(ids))


def vectors(f):
    synthetic = 0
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
    # Fixed-horizon reference rows reconstructed by the v1 trace verifier.
    rows = (ROOT / "rtl/commit-v1.txt").read_bytes()
    if sha256(rows).hexdigest() != VECTORS_SHA256 or len(rows.splitlines()) != 728:
        raise ValueError("Invalid v1 replay fixture")
    f.write(rows.decode("ascii"))
    real = len(rows.splitlines())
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
        if len(s) < 2 or s[0] != "PASS" or int(s[1]) != report["total"]:
            raise ValueError("Commit simulation")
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
