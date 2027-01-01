"""Replay R8 row operators. Requires only Python unless --rtl is selected."""
import argparse
import hashlib
import json
from math import isqrt, exp
from pathlib import Path
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "reference"))
import block

RECORD = HERE / "results.json"
SOURCES = ("math/m12_math.sv", "math/tb.sv", "math/audit.py", "reference/block.py")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def boundaries():
    # For q+1/2, d0 is the largest integer denominator at or above the
    # threshold in magnitude. Check both endpoints of the monotone split.
    witnesses = []
    tested = 0
    for a in range(1, 129):
        lo, hi = 32 + a*a, 32 + a*a + 31*128**2
        for q in range(127):
            d0 = (a*a << 17) // (2*q + 1)**2
            threshold = (2*q + 1) << 28
            for d in (min(hi, max(lo, d0)), min(hi, max(lo, d0+1))):
                g = 1 + isqrt(((1 << 73) - 1) // d)
                require((a*g >= threshold) == (d <= d0), (a, q, d))
                tested += 1
                if d == d0+1:
                    witnesses.append((threshold - a*g, a, d))
    return tested, sorted(witnesses)


def pack(row, width=8):
    return sum((n & ((1 << width)-1)) << (i*width) for i, n in enumerate(row))


def stress_row(a, d):
    # Greedy square decomposition. Skip denominators requiring too many lanes.
    row, rem = [a], d - 32 - a*a
    while rem:
        b = min(128, isqrt(rem))
        row.append(-b)
        rem -= b*b
    if len(row) <= 32:
        row[0] = -a
        return row + [0]*(32-len(row))


def cases(witnesses):
    for seed, variant in [(s, "base") for s in block.SEEDS] + [
            (288, "suffix"), (288, "saturation"), (288, "zeros")]:
        data = block.inputs(seed)
        if variant == "suffix":
            data["x"][128:] = [-x for x in data["x"][128:]]
        if variant == "saturation":
            data["x"] = [127 if i % 3 else -127 for i in range(256)]
            for key in list(data)[1:]:
                data[key] = [7 if i % 3 else -8 for i in range(len(data[key]))]
        if variant == "zeros":
            data = {k: [0]*len(v) for k, v in data.items()}
        stages = block.forward(data)
        for x in (data["x"], stages["r1"]):
            for i in range(0, 256, 32):
                yield "fixture", 0, 0, x[i:i+32], -1
        for i in range(0, 256, 8):
            yield "fixture", 1, i//32, stages["scores"][i:i+8], -1

    for a in range(-128, 128):
        yield "constant", 0, 0, [a]*32, -1
        yield "isolated", 0, 0, [0]*31+[a], -1
    for a in range(1, 128, 2):
        x = stress_row(a, 131072)
        yield "half", 0, 0, x, -1
        yield "half", 0, 0, [a]+x[1:], -1
    for _, a, d in witnesses[:256]:
        x = stress_row(a, d)
        if x:
            yield "near", 0, 0, x, -1
    for q in range(8):
        for x in ([-32768]*8, [32767]*8, [-32768]*(q+1)+[32767]*(7-q),
                  [32767, -32768]*4, [-32768, 32767]*4):
            yield "mask", 1, q, x, -1
    for gap in list(range(257)) + [511, 65535]:
        yield "gap", 1, 7, [32767, 32767-gap]+[-32768]*6, -1

    # Fixed Park-Miller stream, independent of Python's random module.
    value = 288
    for i in range(512):
        for mode, size, modulus in ((0, 32, 256), (1, 8, 65536 if i%2 else 384)):
            row = []
            for _ in range(size):
                value = (16807*value) % 2147483647
                row.append(value % modulus - modulus//2)
            yield "random", mode, (i//2)%8, row, -1
    for mode, latency in ((0, 70), (1, 48)):
        for t in range(latency+1):
            yield "cancel", mode, 7, ([-128, 127]*16 if not mode else list(range(8))), t
            yield "recover", 1-mode, 2, ([2]*8 if not mode else [-127]*32), -1


def capture():
    tested, witnesses = boundaries()
    require(tuple(round(32767*exp(-i/16)) for i in range(193)) == block.EXP, "EXP")
    lut = "".join(f"            8'd{i}: exp_q=15'd{v};\n"
                  for i, v in enumerate(block.EXP) if v)
    require(lut in (HERE/"m12_math.sv").read_text(encoding="ascii"), "RTL table")
    lines, counts, stalls, completed = [], {}, 0, [0, 0]
    for i, (tag, mode, q, x, cancel) in enumerate(cases(witnesses)):
        if mode:
            data = pack(x, 16) | (((1 << 128)-1) << 128)
            y = block.softmax(x[:q+1]) + [0]*(7-q)
        else:
            data, y = pack(x), block.rmsnorm(x)
        stall = (i*13)%9 if cancel < 0 else 0
        stalls += stall
        counts[tag] = counts.get(tag, 0)+1
        completed[mode] += int(cancel < 0)
        lines.append(f"{mode} {q} {stall} {cancel} {data:064x} {pack(y):064x}")
    stream = ("\n".join([str(len(lines))]+lines)+"\n").encode("ascii")
    record = dict(schema="x288.r8.math.v1", sources={
        f: sha((HERE.parent/f).read_bytes().replace(b"\r\n", b"\n")) for f in SOURCES},
        cases=counts, endpoint_checks=tested, transactions=len(lines),
        completed=dict(rms=completed[0], softmax=completed[1]),
        output_stall_cycles=stalls, latency_to_valid=dict(rms=70, softmax=48),
        stream_sha256=sha(stream))
    return record, stream


def simulate(record, stream):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path/"rows.txt").write_bytes(stream)
        subprocess.run(["iverilog", "-g2012", "-Wall", "-s", "tb", "-o", "sim",
                        str(HERE/"m12_math.sv"), str(HERE/"tb.sv")],
                       cwd=tmp, check=True, timeout=60)
        p = subprocess.run(["vvp", "sim"], cwd=tmp, check=True, timeout=120,
                           stdout=subprocess.PIPE, text=True)
        require(f"PASS {record['transactions']}" in p.stdout.splitlines(), p.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run Icarus simulation")
    args = parser.parse_args()
    record, stream = capture()
    require(record == json.loads(RECORD.read_text(encoding="utf-8")), "record mismatch")
    if args.rtl:
        simulate(record, stream)
    print("PASS math", "RTL" if args.rtl else "record", record["transactions"], "transactions")


if __name__ == "__main__":
    main()
