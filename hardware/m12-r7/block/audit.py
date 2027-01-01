"""Replay the complete 256-core block or validate its compact capture."""
from pathlib import Path
import argparse
import hashlib
import json
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from model import block

STAGES = "n1 q k v scores prob ctx proj r1 n2 up act down y".split()
PHASES = "n1 q k v scores prob ctx proj r1 n2 up0 up1 act down y".split()
COUNTS = ("cycles last_input last_commit compute waiting overlapped concurrent_writes "
          "output_stalls pair_beats clears vectors").split()
SRC = ["array/r5/m12_bf16_mac.v", "array/r5/m12_core.v", "array/m12_array.sv",
       "transfer/m12_loader.sv", "block/m12_block.sv", "block/tb.sv"]
FILES = SRC + ["block/exp.svh", "model/block.py"]
RECORD = HERE/"results.json"
MODES = {8: "paced8", 0: "burst8", 2: "overlap8", 1: "burst4", 3: "overlap4", 18: "stream8", 19: "stream4", 23: "stalled4"}
CASES = [(seed, mode, "original") for seed in block.SEEDS for mode in (0, 2, 18, 1, 3, 19)]
CASES += [(288, 8, "original"), (288, 23, "original"), (288, 19, "suffix"),
          (288, 19, "saturation"), (288, 19, "zeros")]


def need(ok, detail):
    if not ok:
        raise ValueError(detail)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture(seed, variation):
    data = block.inputs(seed)
    if variation == "suffix":
        data["x"][128:] = [-x for x in data["x"][128:]]
    elif variation == "saturation":
        data["x"] = [127 if i % 3 else -127 for i in range(256)]
        for name in list(data)[1:]:
            data[name] = [7 if i % 3 else -8 for i in range(len(data[name]))]
    elif variation == "zeros":
        for name in data:
            data[name] = [0]*len(data[name])
    else:
        need(variation == "original", "unknown fixture")
    return data


def pack(data, compact, striped=False):
    x = data["x"]
    w = [v for k in ("wq", "wk", "wv", "wo", "w1", "w2") for v in data[k]]
    need(len(x) == 256 and len(w) == 8192, "dimensions")
    need(all(-127 <= v <= 127 for v in x+w), "input byte outside contract")
    if striped:
        w[6144:] = [data["w2"][64*channel+2*j+offset]
                    for j in range(32) for channel in range(32) for offset in range(2)]
    b = bytes(v & 255 for v in x)
    if compact:
        need(all(-8 <= v <= 7 for v in w), "4-bit encoding would lose information")
        b += bytes((lo & 15) | ((hi & 15) << 4) for lo, hi in zip(w[::2], w[1::2]))
    else:
        b += bytes(v & 255 for v in w)
    return b


def frames(cases):
    lines = [str(len(cases))]
    for seed, mode, change in cases:
        b = pack(fixture(seed, change), mode & 1, mode & 16)
        lines.append(f"{mode} {len(b)//4}")
        lines.extend(f"{v:08x}" for (v,) in struct.iter_unpack("<I", b))
    return ("\n".join(lines)+"\n").encode()


def compile_in(directory):
    subprocess.run(["iverilog", "-g2012", "-I", str(HERE), "-s", "tb", "-o", "sim",
                    *(str(ROOT / f) for f in SRC)], cwd=directory, timeout=360, check=True)


def simulate(directory, cases):
    (directory/"frames.txt").write_bytes(frames(cases))
    subprocess.run(["vvp", "sim"], cwd=directory, check=True, timeout=1500)
    return (directory/"trace.txt").read_text(encoding="ascii").splitlines()

def timing(mode):
    """Predict per-phase issue windows independently of Verilog signal traces."""
    packed, overlap, striped = mode & 1, mode & 2, mode & 16
    words = 1088 if packed else 2112
    tick = 0
    write = []
    while len(write) < words:
        if (not mode & 4 or tick % 7 != 2) and (not mode & 8 or tick % 5 == 0):
            write.append(tick+2)  # Accepted on edge tick+1, committed one edge later.
        tick += 1
    end = write[-1]
    now = 0
    events = set()
    phases = {}

    def after(n):
        """Last committed clock needed for n unpacked weights and all 256 input bytes."""
        return write[63+n//(8 if packed else 4)] if overlap else end

    # (name, weight frontier, local cycles or negative number of vector pairs)
    for name, count, duration in [
        ("n1", 0, 8), ("q", 1024, -16), ("k", 2048, -16), ("v", 3072, -16),
        ("scores", 3072, -4), ("prob", 3072, 32), ("ctx", 3072, -4),
        ("proj", 4096, -16), ("r1", 4096, 1), ("n2", 4096, 8),
        ("up0", 5120, -16), ("up1", 6144, -16), ("act", 6144, 1),
        ("down", 8192, -32), ("y", 8192, 1)
    ]:
        before = len(events)
        if duration > 0:
            start = max(now, after(count))+1
            now = start+duration-1
            events.update(range(start, now+1))
        else:
            for term in range(-duration):
                n = 6144 + (term+1)*64 if name == "down" and striped else count
                start = max(now, after(n))+1
                # First beat includes a zero LOAD. A repeated accumulator cannot
                # be reissued for four clocks. Fresh operands take a register.
                now = start+5 if not term else max(start+1, now+4)
                events.update(range(start, now+1))
            events.update(range(now+1, now+6))
            now += 5
        phases[name] = len(events)-before
    waiting = now-len(events)
    stalls = sent = 0
    while sent < 64:
        if mode & 4 and now % 5 < 2:
            stalls += 1
        else:
            sent += 1
        now += 1
    return dict(cycles=now, last_input=end-1, last_commit=end, compute=len(events),
                waiting=waiting, overlapped=sum(t <= end for t in events),
                concurrent_writes=len(events.intersection(write)), output_stalls=stalls,
                pair_beats=136, clears=9, vectors=9), phases


def stage_digest(values):
    return sha(struct.pack(f"<{len(values)}h", *values))


def build(cases, trace=None):
    """Check all per-clock totals and every scalar before reducing the capture."""
    streams = iter(trace) if trace is not None else None
    samples, tensors = [], {}
    for index, (seed, mode, change) in enumerate(cases):
        data = fixture(seed, change)
        packed = pack(data, mode & 1, mode & 16)
        ref = block.forward(data)
        expected = bytes(v & 255 for v in ref["y"])
        counts, phases = timing(mode)
        if streams is not None:
            need(next(streams) == f"FRAME {index} {mode}", "order")
            received = bytearray()
            for word in range(64):
                tag, payload = next(streams).split()
                need(tag == "OUT" and len(payload) == 8, "readback")
                received.extend(int(payload, 16).to_bytes(4, "little"))
            for key in STAGES:
                tag, *items = next(streams).split()
                need(tag == key and len(items) == len(ref[key]), "dimensions")
                for i, (actual, want) in enumerate(zip(items, ref[key])):
                    need(int(actual) == want,
                         f"frame {index} {key}[{i}] RTL {actual} expected {want}")
            need(received == expected, f"frame {index} egress bytes")
            for tag, labels, pred in (("COUNTS", COUNTS, counts), ("PHASE", PHASES, phases)):
                marker, *items = next(streams).split()
                actual = dict(zip(labels, map(int, items), strict=True))
                need(tag == marker and pred == actual, (index, tag, pred, actual))
        identity = f"{seed}/{change}"
        tensors[identity] = {k: stage_digest(ref[k]) for k in STAGES}
        samples.append(dict(fixture=identity, profile=MODES[mode], mode=mode, words=len(packed)//4,
                            frame_sha256=sha(packed), output_sha256=sha(expected),
                            counters=counts, phase_enabled_cycles=phases))
    if streams is not None:
        need(next(streams, None) is None, "Trailing output")
    return dict(schema="x288.r7.block.v1", sources={p: sha((ROOT/p).read_bytes()) for p in FILES},
                stage_sha256=tensors, frames=samples)


def invariants():
    a = block.forward(fixture(288, "original"))
    b = block.forward(fixture(288, "suffix"))
    need(a["y"][:128] == b["y"][:128] and a["y"][128:] != b["y"][128:], "Causal prefix")
    need(list(a) == STAGES and sum(map(len, a.values())) == 4096, "Stage inventory")
    for value in (8, -9):
        x = fixture(288, "original")
        x["w2"][-1] = value
        pack(x, False)
        try:
            pack(x, True)
        except ValueError:
            continue
        raise ValueError("Lossy packing")
    import re
    table = (HERE / "exp.svh").read_text(encoding="ascii")
    entries = [(int(i), int(v)) for i, v in re.findall(r"(\d+): exp_q = (\d+);", table)]
    need(entries == [(i, v) for i, v in enumerate(block.EXP) if v] and
         "default: exp_q = 0;" in table, "Exponential table")


def self_test(trace, cases):
    # Mutate a captured line, then verify the checker cannot silently accept it.
    for prefix in ("OUT ", "scores ", "prob ", "ctx ", "y ", "COUNTS ", "PHASE "):
        bad = trace.copy()
        idx = next(i for i, line in enumerate(bad) if line.startswith(prefix))
        toks = bad[idx].split()
        toks[1] = f"{int(toks[1], 16)^1:08x}" if prefix == "OUT " else str(int(toks[1])+1)
        bad[idx] = " ".join(toks)
        try:
            build(cases, bad)
        except ValueError:
            continue
        raise ValueError("Accepted modified " + prefix)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="Run all frames and replace block/results.json")
    mode.add_argument("--rtl", action="store_true", help="Run seven selected RTL frames")
    mode.add_argument("--full", action="store_true", help="Run every RTL frame")
    args = parser.parse_args()
    invariants()
    if args.rtl or args.full or args.capture:
        cases = CASES if not args.rtl else [CASES[i] for i in (0, 4, 5, 19, 20, 21, 22)]
        with tempfile.TemporaryDirectory() as folder:
            compile_in(Path(folder))
            trace = simulate(Path(folder), cases)
        observed = build(cases, trace)
        self_test(trace, cases)
        print(f"PASS 256-core block RTL | {len(cases)} frames | {4096*len(cases):,} stage values")
        if args.capture:
            RECORD.write_bytes((json.dumps(observed, indent=2)+"\n").encode())
    need(json.loads(RECORD.read_bytes()) == build(CASES), "Archived block or environment mismatch")
    print("PASS block archive | fixed-point reference, wire format, stage hashes and cycle accounting")


if __name__ == "__main__":
    main()
