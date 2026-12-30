"""Exhaustive single-code coverage, protocol faults and model-derived W12 samples."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class Driver:
    def __init__(self, f):
        self.f = f
        self.cycles = self.outputs = self.stalls = self.faults = 0
        self.tick(reset=True)

    def tick(self, tag=None, data=b"", word=0, ready=True, reset=False):
        if reset:
            self.pos = 0
            self.wait = None
            self.fault = False
        allow = not reset and not self.fault
        take = allow and (self.wait is None or ready)
        valid = allow and self.wait is not None
        last, expected = self.wait if valid else (False, 0)
        drive = (reset << 4) | ((tag is not None) << 3) | ((tag or 0) << 1) | ready
        ctl = (take << 3) | (valid << 2) | (self.fault << 1) | last
        print(f"{drive:x} {int.from_bytes(data, 'little'):x} {ctl:x} {expected:x}", file=self.f)
        self.cycles += 1
        self.stalls += valid and not ready
        if valid and ready:
            self.outputs += 1
            self.wait = None
        if tag is not None and take:
            if tag != self.pos:
                self.fault = True
                self.faults += 1
            else:
                if tag:
                    self.wait = (tag == 2, word)
                self.pos = (self.pos + 1) % 3
            return True
        return False

    def send(self, hi, lo, expected, rng):
        if len(hi) != 64 or len(lo) != 128 or len(expected) != 256:
            raise ValueError("Block dimensions")
        for i, b in enumerate((hi, lo[:64], lo[64:])):
            while rng.random() < 0.2:
                self.tick(ready=rng.random() < 0.55)
            word = 0 if not i else int.from_bytes(expected[128 * (i - 1) : 128 * i], "little")
            for _ in range(500):
                if self.tick(i, b, word, ready=rng.random() < 0.52):
                    break
            else:
                raise RuntimeError("Deadlock")


def stress(d):
    rng = random.Random(9217)
    for base in range(0, 4096, 128):
        codes = list(range(base, base + 128))
        rng.shuffle(codes)
        lo = bytes(c % 256 for c in codes)
        hi = bytes((a >> 8) | ((b >> 8) << 4) for a, b in zip(codes[::2], codes[1::2]))
        exp = struct.pack("<128H", *[((x % 2048) * 8) + (32768 if x >= 2048 else 0) for x in codes])
        d.send(hi, lo, exp, rng)
    d.tick()
    if d.outputs != 64 or not d.stalls:
        raise AssertionError("Missing complete output")
    for pos in range(3):
        for bad in range(4):
            if bad == pos:
                continue
            for i in range(pos):
                d.tick(i, bytes(64))
            d.tick(bad)
            d.tick(0)
            d.tick(1)
            if not d.fault:
                raise AssertionError("Sticky fault")
            d.tick(reset=True)
    for phase in range(4):
        for i in range(phase):
            d.tick(i, bytes(64))
        d.tick(reset=True, ready=False)
        d.tick()
    if d.faults != 9:
        raise AssertionError("Coverage")


def checkpoint(d, path):
    import numpy as np
    from model import qwen
    from engine import split12

    raw = Path(path) / "model.safetensors"
    qwen._verify(raw)
    with raw.open("rb") as f:
        n = int.from_bytes(f.read(8), "little")
        desc = json.loads(f.read(n))
    count = changed = matrices = blocks = 0
    peak = 0.0
    rng = random.Random(9218)
    evidence = sha256()
    for name, item in sorted(desc.items()):
        if len(item.get("shape", [])) != 2 or name == "lm_head.weight":
            continue
        if item["dtype"] != "BF16":
            raise ValueError(name)
        src = np.memmap(
            raw,
            dtype="<u2",
            mode="r",
            offset=8 + n + item["data_offsets"][0],
            shape=tuple(item["shape"]),
        )
        matrices += 1
        for start in range(0, len(src), 1024):
            part = src[start : start + 1024]
            full = (part.astype("<u4") << 16).view("<f4")
            half = full.astype("<f2")
            lo, hi = split12(full)
            high = hi.view(np.uint8)
            header = np.empty(lo.shape, dtype=np.uint8)
            header[:, 0::2] = high % 16
            header[:, 1::2] = high // 16
            bits = (
                (header.astype("<u2") % 8) * 2048
                + lo.astype("<u2") * 8
                + (header.astype("<u2") // 8) * 32768
            )
            out = bits.view("<f2")
            err = np.abs(out.astype("<f4") - half.astype("<f4"))
            peak = max(peak, float(err.max()))
            count += out.size
            changed += int(np.count_nonzero(err))
            if start == 0 or start + len(part) == len(src):
                j = 0 if start == 0 else len(part) - 1
                a, b, c = lo[j, :128].tobytes(), hi[j, :32].tobytes(), bits[j, :128].tobytes()
                d.send(b, a, c, rng)
                evidence.update(b + a + c)
                blocks += 1
    d.tick()
    if peak > 2**-22 or matrices != 197:
        raise AssertionError((peak, matrices))
    return dict(
        matrices=matrices,
        weights=count,
        changed=changed,
        max_abs=peak,
        blocks=blocks,
        sample_hash=evidence.hexdigest(),
    )


def run(argv, cwd):
    flags = subprocess.CREATE_NO_WINDOW | subprocess.IDLE_PRIORITY_CLASS if os.name == "nt" else 0
    p = subprocess.run(argv, cwd=cwd, creationflags=flags, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(p.stdout + p.stderr)
    return p.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--synth", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for f in ("x288_w12.sv", "tb_w12.sv"):
            shutil.copyfile(ROOT / "rtl" / f, tmp / f)
        record = {}
        with (tmp / "trace.txt").open("w", encoding="ascii") as f:
            d = Driver(f)
            stress(d)
            record["codes"] = 4096
            record["faults"] = d.faults
            if args.model_dir:
                record["checkpoint"] = checkpoint(d, args.model_dir)
        run(
            [
                "iverilog",
                "-g2012",
                "-Wall",
                "-s",
                "tb_w12",
                "-o",
                "sim",
                "x288_w12.sv",
                "tb_w12.sv",
            ],
            tmp,
        )
        result = run(["vvp", "sim"], tmp)
        if f"PASS cycles={d.cycles} outputs={d.outputs}" not in result.splitlines():
            raise AssertionError(result)
        record.update(cycles=d.cycles, transfers=d.outputs, stalled_cycles=d.stalls)
        if args.synth:
            tool = shutil.which("yosys") or shutil.which("yowasp-yosys")
            if not tool:
                raise RuntimeError("Missing Yosys")
            script = (
                "read_verilog -sv x288_w12.sv; synth -top x288_w12 -noabc; "
                "check -assert; tee -o stat.json stat -json"
            )
            run([tool, "-q", "-p", script], tmp)
            info = json.loads((tmp / "stat.json").read_bytes())["design"]
            record.update(generic_cells=info["num_cells"], cell_types=info["num_cells_by_type"])
        print(record)
        args.out.parent.mkdir(exist_ok=True, parents=True)
        args.out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
