"""Seeded, independent numerical and transaction oracle. Standard library only."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SEED = 288041
VARIANTS = ((2, 36), (3, 36), (3, 48), (5, 48), (5, 64))
FILES = ("x288_hbm_map.sv", "x288_vector.sv", "tb_vector.sv")


def route(addr, s):
    stripe, low = divmod(addr, 2**21)
    group, quadrant = divmod(stripe, 4)
    line, byte = divmod(group * 2**21 + low, 256)
    row, slot = divmod(line, s)
    return quadrant*s + slot, row*256 + byte


def inverse(stack, local, s):
    quadrant, slot = divmod(stack, s)
    row, byte = divmod(local, 256)
    group, low = divmod((row*s + slot)*256 + byte, 2**21)
    return (group*4 + quadrant)*2**21 + low


def pack(values):
    return sum((x & 65535) << (16*i) for i, x in enumerate(values))


def vectors(s, c, seed):
    rng = random.Random(seed)
    cap = (4*s*c) << 30
    lines = []
    memory = {}

    def add(*parts):
        lines.append(" ".join(str(x) for x in parts))

    addresses = {0, 1, 255, 256, cap-1, cap, cap+1, 2**41-1}
    for power in range(8, 41):
        addresses.update((2**power-1, 2**power, 2**power+1))
    for stack in range(4*s):
        for local in (0, 255, 256, (c << 30)-1):
            addresses.add(inverse(stack, local, s))
    addresses.update(rng.randrange(2**41) for _ in range(2048))
    addresses.update(rng.randrange(cap) for _ in range(2048))
    for addr in sorted(addresses):
        stack, local = route(addr, s)
        if addr < cap and (inverse(stack, local, s) != addr or local >= c << 30):
            raise ValueError("Reference mapping")
        add(0, f"{addr:x}", int(addr < cap), f"{stack:x}", f"{local:x}")

    def command(op, a, b, d, n, scale):
        add(2, *(f"{value:x}" for value in (op, a, b, d, n, scale & 65535)))

    def preload(addr, values):
        memory[addr] = values
        add(1, f"{addr:x}", f"{pack(values):x}")

    def transfer(addr, write=False, value=None, fault=False):
        stack, local = route(addr, s)
        data = value if write else pack(memory[addr])
        add(3, int(write), f"{addr:x}", f"{stack:x}", f"{local:x}", f"{data:x}",
            int(fault), rng.randrange(5), rng.randrange(6))

    def complete(status):
        add(4, status, rng.randrange(1, 6))

    def run(op, a, b, d, n, scale):
        command(op, a, b, d, n, scale)
        dot = 0
        for i in range(0, n*8, 8):
            transfer(a+i)
            transfer(b+i)
            pairs = list(zip(memory[a+i], memory[b+i]))
            if op == 0:
                dot += sum(x*y for x, y in pairs)
            else:
                memory[d+i] = [min(32767, max(-32768, x-scale*y)) for x, y in pairs]
                transfer(d+i, True, pack(memory[d+i]))
        if op == 0:
            transfer(d, True, dot % 2**64)
        complete(0)
        if op == 0:
            add(6, f"{d:x}", f"{dot % 2**64:x}")
        else:
            for i in range(0, n*8, 8):
                add(6, f"{d+i:x}", f"{pack(memory[d+i]):x}")
        return dot

    for abort in range(3):
        command(0, 0, 8, 16, 0 if abort == 2 else 1, 1)
        add(5, abort)
    for desc in (
        (2, 0, 8, 16, 1), (3, 0, 8, 16, 1), (0, 0, 8, 16, 0),
        (0, 1, 8, 16, 1), (0, 0, 9, 16, 1), (1, 0, 8, 17, 1),
        (0, cap, 8, 16, 1), (0, 0, cap-8, 16, 2), (0, 0, 8, cap, 1),
        (1, 0, 16, cap-8, 2), (1, 0, 64, 8, 3), (1, 0, 64, 56, 3),
        (0, 2**41-8, 0, 8, 65535),
    ):
        command(*desc, 0)
        complete(1)
    for fault in range(3):
        preload(0, [1]*4)
        preload(8, [2]*4)
        command(0, 0, 8, 16, 1, 0)
        for j in range(fault+1):
            transfer(j*8, j == 2, 8, fault == j)
        complete(2)

    # A true dependency chain: the second DOT reads the updated weights from RAM.
    a, b, d = 0x1000, 0x2000, cap-8
    preload(a, [7, -3, 5, 11])
    preload(b, [1, -2, 2, 1])
    before = run(0, a, b, d, 1, 0)
    run(1, a, b, a, 1, 2)
    after = run(0, a, b, d, 1, 0)
    if (before, after) != (34, 14):
        raise ValueError("Gradient example")

    for i in range(72):
        n = 64 if i < 2 else rng.randint(1, 32)
        a = (2**21 * (1 + i % 4) - 8) if i % 3 == 0 else cap - n*8
        b = 0x2100 + 2**21 * (i % 4)
        d = 0x4200 + 2**21 * (i % 4)
        for j in range(n):
            x = [rng.randint(-32768, 32767) for _ in range(4)]
            y = [rng.randint(-32768, 32767) for _ in range(4)]
            preload(a+j*8, [-32768]*4 if i < 2 else x)
            preload(b+j*8, [-32768 if i == 0 else 32767]*4 if i < 2 else y)
        op = 0 if i < 2 else i % 2
        if op:
            d = (d, a, b, cap - n*8 if a < cap//2 else d)[(i//2) % 4]
        run(op, a, b, d, n, (0, 1, -1, 32767, -32768, 2, -3)[i % 7])
    add(9)
    return ("\n".join(lines)+"\n").encode("ascii")


def execute(args, cwd):
    proc = subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=240)
    if proc.returncode:
        raise RuntimeError(proc.stdout[-3000:])
    return proc.stdout


def synthesis_tool():
    for tool in ("yosys", "yowasp-yosys"):
        if shutil.which(tool):
            return [tool]
    if importlib.util.find_spec("yowasp_yosys"):
        return [sys.executable, "-B", "-c",
                "import sys,yowasp_yosys as y;sys.exit(y.run_yosys(sys.argv[1:]))"]
    raise RuntimeError("Install Yosys or YoWASP Yosys for --synth")


def verify(work, synth, seed):
    work.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copyfile(HERE / name, work / name)
    result = dict(seed=seed, variants={}, iverilog=execute(["iverilog", "-V"], work).splitlines()[0],
                  sha256={name: hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                          for name in (*FILES, "verify.py")})
    if synth:
        tool = synthesis_tool()
        result["yosys"] = execute(tool + ["-V"], work).split(" (")[0]
    for s, c in VARIANTS:
        label = f"{s*4}x{c}"
        v = vectors(s, c, seed)
        (work / "vectors.txt").write_bytes(v)
        execute(["iverilog", "-g2012", "-Wall", "-s", "tb_vector",
                 f"-Ptb_vector.S={s}", f"-Ptb_vector.C={c}", "-o", "sim.vvp", *FILES], work)
        out = execute(["vvp", "sim.vvp"], work)
        (work / (label+".sim.log")).write_text(out, encoding="utf-8")
        if not out.startswith("PASS "):
            raise RuntimeError(out)
        row = dict(re.findall(r"(\w+)=(\d+)", out.splitlines()[0]))
        row = {k: int(v) for k, v in row.items()}
        row["vectors_sha256"] = hashlib.sha256(v).hexdigest()
        result["variants"][label] = row
        print(label, out.splitlines()[0], flush=True)
        if synth:
            script = ("read_verilog -sv x288_hbm_map.sv x288_vector.sv; "
                      f"chparam -set S {s} -set C {c} x288_vector; "
                      "synth -flatten -noabc -top x288_vector; check -assert; stat")
            log = execute(tool + ["-p", script], work)
            (work / (label+".synth.log")).write_text(log, encoding="utf-8")
            section = log.split("=== x288_vector ===")[-1]
            cells = re.findall(r"^\s*(\d+)\s+(\$_\S+)", section, flags=re.M)
            if not cells or "Found and reported 0 problems" not in log:
                raise RuntimeError(section[-1200:])
            row["generic_cells"] = {name: int(n) for n, name in cells}
            row["generic_count"] = sum(row["generic_cells"].values())
            print(label, row["generic_count"], "generic cells excluding scope markers", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--synth", action="store_true")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--work", type=Path, help="dedicated scratch directory, files overwritten")
    args = parser.parse_args()
    if args.work:
        report = verify(args.work, args.synth, args.seed)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            report = verify(Path(tmp), args.synth, args.seed)
    if args.output:
        args.output.write_bytes((json.dumps(report, indent=2)+"\n").encode("ascii"))
