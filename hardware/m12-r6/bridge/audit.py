"""Replay a subset of the projection workload on one complete R6 RTL island."""
from pathlib import Path
import tempfile
import json
import struct
import argparse
import hashlib
import subprocess

HERE = Path(__file__).resolve().parent
RTL = HERE.parent / "rtl"
R5 = RTL / "r5"
SOURCES = [*sorted((R5 / "rtl").glob("*.v")), R5 / "memory/m12_sram.v",
           *sorted((R5 / "memory/models").glob("*.v"))]
SHAPES = [(1024, 1024, "DOT2"), (1024, 3072, "BF16"), (896, 896, "DOT2")]
RECORD = HERE / "results.json"


def vectors():
    lines = []
    for k, n, mode in SHAPES:
        dot = mode == "DOT2"
        width = 2 if dot else 1
        data = hashlib.shake_256(f"X288-M12-R6/{k}/{n}/{mode}".encode()).digest(k * 9)
        x = [v - 128 if dot else v % 16 - 8 for v in data]

        def pack(row, i):
            q = row*k+i
            if dot:
                return (x[q] & 255) + ((x[q+1] & 255) << 8)
            return struct.unpack("<I", struct.pack("<f", x[q]))[0]

        for pitch, shared in ((1, 0), (8, 0), (1, 1), (8, 1)):
            lines.append(f"{int(dot)} {pitch} {shared}")
            for part in range(2):
                start, stop = 32 * width * part, 32 * width * (part+1)
                for row in range(1, 9):
                    for i in range(start, stop, width):
                        lines.append(f"{pack(0,i):08x} {pack(row,i):08x}")
                for row in range(1, 9):
                    a = sum(x[j] * x[row*k+j] for j in range(stop))
                    answer = a & 0xffffffff if dot else struct.unpack("<I", struct.pack("<f", a))[0]
                    lines.append(f"{answer:08x}")
    return ("\n".join(lines)+"\n").encode()


def replay(xor):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d/"vectors.txt").write_bytes(vectors())
        src = (RTL/"m12_fabric.v").read_bytes()
        if src.count(b".XOR_BANK(0)") != 1:
            raise ValueError("Check fabric configuration")
        if xor:
            src = src.replace(b".XOR_BANK(0)", b".XOR_BANK(1)")
        (d/"fabric.v").write_bytes(src)
        subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tile", "-o", "tile",
                        *SOURCES, "fabric.v", HERE/"tile.sv"], cwd=d, timeout=120, check=True)
        proc = subprocess.run(["vvp", "tile"], cwd=d, timeout=180, text=True, stdout=subprocess.PIPE)
        if proc.returncode:
            raise ValueError(proc.stdout[-1200:])
        return [list(map(int, line.split()[1:])) for line in proc.stdout.splitlines()
                if line.startswith("OK ")]


def capture():
    return dict(vectors_sha256=hashlib.sha256(vectors()).hexdigest(),
                columns=["job", "tile", "host_write", "submit_through_fence", "readback"],
                low=replay(False), xor_variant=replay(True))


def check(q):
    if q["vectors_sha256"] != hashlib.sha256(vectors()).hexdigest():
        raise ValueError("Vectors differ")
    if q["columns"] != ["job", "tile", "host_write", "submit_through_fence", "readback"]:
        raise ValueError("Phase labels")
    for mode in ("low", "xor_variant"):
        if len(q[mode]) != 24:
            raise ValueError("Incomplete run")
        for idx, (job, part, load, submit, read) in enumerate(q[mode]):
            if (job, part) != divmod(idx, 2) or load != read * (64 if job % 4 < 2 else 36) or min(load, submit, read) <= 0:
                raise ValueError("Transfer count or order")
            expected = (540 if mode == "low" and job % 2 else 356) + 2 * part
            if read != 40 or submit != expected:
                raise ValueError("I/O or issue cycle regression")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--rtl", action="store_true")
    cli.add_argument("--capture", action="store_true")
    args = cli.parse_args()
    if args.capture:
        q = capture()
        check(q)
        RECORD.write_bytes((json.dumps(q, indent=2)+"\n").encode())
    ref = json.loads(RECORD.read_bytes())
    check(ref)
    if args.rtl and ref != capture():
        raise ValueError("RTL mismatch")
    print("Bridge PASS | 48 tiles, 384 partial sums |", "Icarus" if args.rtl or args.capture else "record")
