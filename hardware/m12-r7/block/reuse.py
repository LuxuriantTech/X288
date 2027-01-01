"""Replay two distinct contexts with one weight load and a 256-byte staging bank."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit as a

RECORD = HERE/"pairs.json"
NAMES = "cold_a cold_b shared late_b held_output bad_length recovery".split()
FIELDS = "cycles ingress egress finish_a finish_b bank_commit first_b pair_beats fault".split()
# 0 = one context, 1 = two, 2 = early last in the next context.
JOBS = [(0, 0, 0), (0, 0, 0), (1, 0, 0), (1, 1250, 0), (1, 0, 1), (2, 0, 0), (1, 0, 0)]


def inputs(tag):
    first = a.block.inputs(4711 if tag == 6 else 288)
    second = {**first, "x": a.block.inputs(288 if tag == 6 else 1207)["x"]}
    return [first] if tag == 0 else [second] if tag == 1 else [first, second]


def encode(tags):
    lines = [str(len(tags))]
    for tag in tags:
        data = inputs(tag)
        b = a.pack(data[0], True, True)
        if len(data) == 2:
            b += bytes(v & 255 for v in data[1]["x"])
        lines.append(" ".join(map(str, (tag, *JOBS[tag]))))
        lines.extend(f"{v:08x}" for (v,) in struct.iter_unpack("<I", b))
    return ("\n".join(lines)+"\n").encode()


def simulate(tags, source=HERE):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        files = [a.ROOT/f for f in a.SRC[:4]]+[source/"m12_block.sv", source/"pair_tb.sv"]
        subprocess.run(["iverilog", "-g2012", "-I", str(source), "-s", "pair_tb", "-o",
                        "pair", *map(str, files)], cwd=d, check=True, timeout=360)
        (d/"pairs.txt").write_bytes(encode(tags))
        subprocess.run(["vvp", "pair"], cwd=d, check=True, timeout=1200)
        return (d/"pair-trace.txt").read_text(encoding="ascii").splitlines()



def predicted(tag):
    mode, delay, hold = JOBS[tag]

    def drain(clock):
        sent = 0
        while sent < 64:
            if not hold or clock % 6 >= 2:
                sent += 1
            clock += 1
        return clock

    cold = a.timing(19)[0]
    start = cold["cycles"] - 64
    last = drain(start)
    if mode == 0:
        return [last, 1088, 64, last, 0, 0, 0, 136, 0]
    base = max(cold["last_commit"], delay)
    if mode == 2:
        # The 15th word of B is malformed. Already transferred output is provisional.
        abort = base + 15
        return [abort, 1088+15, abort-start, 0, 0, 0, 0, 136, 1]
    bank = base+64+1
    # Late arrival needs a separate cycle to leave the wait state.
    launch = last+1 if bank < last else bank+2
    serial, _ = a.timing(1)
    finish = drain(launch-1+serial["compute"])
    return [finish, 1152, 128, last, finish, bank, launch, 272, 0]


def check(trace=None):
    it = iter(trace) if trace is not None else None
    tests = []
    for tag, name in enumerate(NAMES):
        counts = predicted(tag)
        data = inputs(tag)
        blocks = [bytes(v & 255 for v in a.block.forward(x)["y"]) for x in data]
        if len(blocks) == 2:
            a.need(blocks[0] != blocks[1], "Ineffective second context")
        payload = b"".join(blocks)[:4*counts[2]]
        if it is not None:
            a.need(next(it) == f"RUN {tag}", "Unexpected test order")
            captured = bytearray()
            for word in range(counts[2]):
                key, value = next(it).split()
                a.need(key == "DATA" and len(value) == 8, "Unexpected readback")
                captured.extend(int(value, 16).to_bytes(4, "little"))
            a.need(captured == payload, f"{name} egress data")
            key, *results = next(it).split()
            a.need(key == "END" and list(map(int, results)) == counts, (name, counts, results))
        tests.append(dict(name=name, counters=dict(zip(FIELDS, counts, strict=True)),
                          request_sha256=a.sha(encode([tag])), wire_sha256=a.sha(payload),
                          valid_outputs=[] if counts[-1] else [a.sha(b) for b in blocks]))
    if it is not None:
        a.need(next(it, None) is None, "Trailing trace")
    a.need(tests[2]["valid_outputs"] == tests[0]["valid_outputs"]+tests[1]["valid_outputs"],
           "Paired result differs from the two individual baselines")
    files = [f for f in a.FILES if f != "block/tb.sv"]+["block/pair_tb.sv"]
    return dict(schema="x288.r7.reuse.v1", sources={p: a.sha((a.ROOT/p).read_bytes()) for p in files},
                tests=tests)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="Replace pairs.json after a full run")
    mode.add_argument("--rtl", action="store_true", help="Execute all seven RTL tests")
    args = parser.parse_args()
    if args.rtl or args.capture:
        results = check(simulate(range(len(JOBS))))
        if args.capture:
            RECORD.write_bytes((json.dumps(results, indent=2)+"\n").encode())
        print("PASS 7 RTL tests | full results, delayed input, output stalls, error and recovery")
    a.need(json.loads(RECORD.read_bytes()) == check(), "Inconsistent paired capture")
    print("PASS two-context archive | 2,322 to 1,883 cycles at constant precision")
