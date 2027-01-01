"""Encode real stimuli and check every observed write of the R8 RTL."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT/"reference"))
import block

SRC = """reference/m12_bf16_mac.v reference/m12_core.v reference/m12_array.sv
memory/models/RM_IHPSG13_1P_512x32_c2_bm_bist.v
memory/models/RM_IHPSG13_1P_core_behavioral_bm_bist.v
memory/m12_bank.v math/m12_math.sv rtl/m12_quant.sv rtl/m12_dma.sv
rtl/m12_transformer.sv sim/tb.sv""".split()
PHASES = "n1 q k v scores prob ctx proj r1 n2 up0 up1 act down y send".split()
NAMES = "serial overlap stalled truncated".split()
CASES = [(seed, mode, "original") for seed in block.SEEDS for mode in (0, 1)]
CASES += [(288, 2, "original"), (288, 1, "suffix"), (288, 1, "saturation"),
          (288, 3, "original"), (288, 1, "zeros")]
RECORD = HERE/"results.json"


def need(ok, explanation):
    if not ok:
        raise ValueError(explanation)


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def fixture(seed, variation):
    data = block.inputs(seed)
    if variation == "suffix":
        data["x"][128:] = [-x for x in data["x"][128:]]
    elif variation == "saturation":
        data["x"] = [127 if i % 3 else -127 for i in range(256)]
        for key in list(data)[1:]:
            data[key] = [7 if i % 3 else -8 for i in range(len(data[key]))]
    elif variation == "zeros":
        for key in data:
            data[key] = [0]*len(data[key])
    else:
        need(variation == "original", "Unknown input")
    return data


def pack(data):
    raw = bytearray()
    for col in range(4):
        for bank in range(32):
            for k in range(2):
                v = data["x"][8*bank + 2*col+k]
                need(-127 <= v <= 127, "Activation range")
                raw.append(v & 255)
    for name in ("wq", "wk", "wv", "wo", "w1", "w2"):
        width = 64 if name == "w2" else 32
        for half in range(2 if name == "w1" else 1):
            for col in range(0, width, 2):
                for bank in range(32):
                    off = (32*half+bank)*width+col
                    a, b = data[name][off:off+2]
                    need(-8 <= a <= 7 and -8 <= b <= 7, "Lossy four-bit weight")
                    raw.append((a & 15) | ((b & 15) << 4))
    need(len(raw) == 4352, "Frame length")
    return bytes(raw)


def inputs(cases):
    lines = [str(len(cases))]
    for seed, mode, change in cases:
        lines.append(str(mode))
        lines.extend(f"{d:08x}" for (d,) in struct.iter_unpack("<I", pack(fixture(seed, change))))
    return ("\n".join(lines)+"\n").encode()


def compile_in(path, parallel=1):
    subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", "tb", f"-Ptb.PARALLEL={parallel}", "-o", "sim",
                    *(str(ROOT/f) for f in SRC)], cwd=path, check=True, timeout=360)


def simulate(path, cases):
    (path/"inputs.txt").write_bytes(inputs(cases))
    subprocess.run(["vvp", "sim"], cwd=path, timeout=2400, check=True)
    return (path/"trace.txt").read_text(encoding="ascii").splitlines()


def expected(data):
    """Build the tensor address image independently of timing and serialization."""
    t = block.forward(data)
    mem = {}

    def add(addr, bank, pair, width=8):
        x, y = pair
        need((addr, bank) not in mem, "Aliased storage")
        mem[addr, bank] = (x % (1 << width)) | ((y % (1 << width)) << width)

    for name, base in zip("x n1 q k v scores prob ctx proj r1 n2 up act down y".split(),
                          (0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 52, 60, 64), strict=True):
        values = data["x"] if name == "x" else t[name]
        for a in range(0, len(values), 2):
            token, channel = divmod(a, 64 if len(values) == 512 else 32)
            if name == "v":
                for bank in (channel, channel+1):
                    if not token % 2:
                        add(base+token//2, bank, (values[token*32+bank], values[token*32+32+bank]))
            else:
                add(base+4*(channel//32)+(channel%8)//2, token*4+(channel%32)//8,
                    values[a:a+2], 16 if name == "scores" else 8)
    for name, base in zip(("wq", "wk", "wv", "wo", "w1", "w2"), (128, 144, 160, 176, 192, 224),
                          strict=True):
        width = 64 if name == "w2" else 32
        for a in range(0, len(data[name]), 2):
            d, j = divmod(a, width)
            add(base+(d//32)*16+j//2, d%32, data[name][a:a+2])
    need(len(mem) == 6272, "Inventory")
    return mem, t


def split_trace(trace):
    cases = []
    current = []
    for line in trace:
        if line.startswith("BEGIN "):
            need(not current and int(line.split()[1]) == len(cases), "Test order")
        current.append(line)
        if line.startswith("END "):
            cases.append(current)
            current = []
    need(not current, "Incomplete trace")
    return cases


def verify(lines, case, parallel):
    """The trace records bank owners and wire values, never oracle inputs."""
    from collections import deque
    seed, mode, change = case
    need(lines[0].startswith("BEGIN ") and int(lines[0].split()[2]) == mode, "Mode")
    data = fixture(seed, change)
    target, tensors = expected(data)
    mem = {}
    pending = {}
    replies = [deque() for _ in range(32)]
    above = [0]*32
    counters = dict(read_a=0, read_b=0, writeback=0, scatter=0,
                    two_way=0, three_way=0, losers=0, busy=0, shared=0,
                    max_wait=0, bank_peak=0, last_write=0)
    waits = [[0]*3 for _ in range(32)]
    retry = [[None]*3 for _ in range(32)]
    phase_start = []
    out = bytearray()
    last = -1
    phase = -1
    for line in lines[1:-1]:
        tag, *items = line.split()
        if tag == "PH":
            p, tick = map(int, items)
            need(p == phase+1 and (not phase_start or tick > phase_start[-1]), "Phase order")
            phase_start.append(tick)
            phase = p
        elif tag == "BUS":
            need(not pending, "Missing write data")
            tick, write, aa, ab, ad = map(int, items[:5])
            need(last < tick and write in (0, 1), "Bank clock")
            last = tick
            ra, rb, dd, ga, gb, gd = (int(s, 16) for s in items[5:])
            need(not ((ga & gb) | (ga & gd) | (gb & gd)), "Single port")
            need((ga | gb | gd) == (ra | rb | dd) and (ra | rb | dd) > 0, "Work conservation")
            need((ra | rb | dd) < 1 << 32, "Bank mask")
            counters["busy"] += 1
            counters["bank_peak"] = max(counters["bank_peak"], (ga | gb | gd).bit_count())
            if gd:
                counters["last_write"] = tick
                counters["shared"] += int(bool(ga | gb))
            for b in range(32):
                contenders = [p for p, mask in enumerate((ra, rb, dd)) if mask >> b & 1]
                for p, old in enumerate(retry[b]):
                    if old is not None:
                        need(p in contenders and old == ((aa, write), (ab, 0), (ad, 1))[p],
                             "Request dropped or address changed before grant")
                if not contenders:
                    continue
                count = len(contenders)
                counters["two_way"] += count == 2
                counters["three_way"] += count == 3
                counters["losers"] += count-1
                port = min(contenders, key=lambda p: (p-above[b]) % 3)
                need(((ga, gb, gd)[port] >> b) & 1, (tick, b, "Wrong priority"))
                above[b] = (port+1) % 3
                for p in contenders:
                    waits[b][p] = 0 if p == port else waits[b][p]+1
                    retry[b][p] = None if p == port else ((aa, write), (ab, 0), (ad, 1))[p]
                    counters["max_wait"] = max(counters["max_wait"], waits[b][p])
                key = ((aa, ab, ad)[port], b)
                if port == 2 or (port == 0 and write):
                    need(key not in mem and key in target, ("Write address", key))
                    need((key[0] < 4 or key[0] >= 128) == (port == 2), "Wrong writer")
                    if port == 0:
                        need(0 <= phase < 15 and 4+4*phase <= key[0], "Write phase")
                        lo = (4,8,12,16,20,24,28,32,36,40,44,48,52,60,64)[phase]
                        need(lo <= key[0] < lo+(8 if phase==12 else 4), "Wrong tensor region")
                    pending[b] = ("D" if port == 2 else "W", key)
                    counters["scatter" if port == 2 else "writeback"] += 1
                else:
                    need(key in mem, ("Read before write", tick, key))
                    replies[b].append(mem[key])
                    counters["read_b" if port == 1 else "read_a"] += 1
        elif tag in ("D", "W"):
            b, value = int(items[0]), int(items[1], 16)
            want, key = pending.pop(b)
            need(want == tag and target[key] == value, (tag, key, value, target[key]))
            mem[key] = value
        elif tag == "R":
            b = int(items[0])
            need(replies[b] and replies[b].popleft() == int(items[1], 16), ("Read response", b))
        elif tag == "OUT":
            out.extend(int(items[0], 16).to_bytes(4, "little"))
        else:
            raise ValueError(f"Unknown event {tag}")

    end, *counts = lines[-1].split()
    cycles, sent, got, dots, stalls, fault = map(int, counts)
    need(end == "END" and not pending and counters["max_wait"] <= 2, "Final checks")
    need(counters["losers"] == counters["two_way"] + 2*counters["three_way"], "Conflicts")
    need(phase_start[0] == 1 and cycles >= last and cycles >= phase_start[-1], "Clock interval")
    if mode == 3:
        need([sent, got, fault] == [631, 0, 1] and not out, "Truncated frame escaped")
    else:
        need([sent, got, dots, fault] == [1088, 64, 136, 0] and len(phase_start)==16, "Complete block")
        need(mem == target and not any(replies), "Incomplete tensor replay")
        need(not any(a is not None for bank in retry for a in bank), "Pending request")
        need(counters["scatter"] == 4224 and counters["writeback"] == 2048, "Write volume")
        want = bytes(tensors["y"][8*b+2*c+k] & 255 for c in range(4) for b in range(32) for k in range(2))
        need(out == want, "Final wire bytes")
        need(not stalls if mode!=2 else stalls>0, "Expected backpressure")
    normalized = [lines[0].split()[-1], *lines[1:]]
    ends = phase_start[1:]+[cycles+1]
    phases = dict(zip(PHASES, (b-a for a, b in zip(phase_start, ends, strict=True))))
    need(sum(phases.values()) == cycles, "Clock partition")
    return dict(seed=seed, fixture=change, profile=NAMES[mode], math_units=8 if parallel else 1,
                cycles=cycles, input_words=sent, output_words=got, dot2_beats=dots, fault=fault,
                output_stalls=stalls, ports=counters, phase_clocks=phases,
                request_sha256=digest(pack(data)), trace_sha256=digest("\n".join(normalized).encode()),
                output_sha256=None if fault else digest(bytes(x & 255 for x in tensors["y"])))


def summarize(trace, cases, parallel):
    return [verify(lines, case, parallel)
            for lines, case in zip(split_trace(trace), cases, strict=True)]


def group(parallel):
    return CASES if parallel else CASES[:2]


def capture_file(parallel):
    return HERE/("eight.txt.gz" if parallel else "one.txt.gz")


def archive(parallel):
    import gzip
    return gzip.decompress(capture_file(parallel).read_bytes()).decode("ascii").splitlines()


def save_trace(lines, parallel):
    import gzip
    payload = ("\n".join(lines)+"\n").encode("ascii")
    capture_file(parallel).write_bytes(gzip.compress(payload, compresslevel=6, mtime=0))


def record():
    multi, single = (summarize(archive(n), group(n), n) for n in (1, 0))
    need([v["cycles"] for v in multi] == [2318, 1522]*3+[1633, 1522, 1522, 692, 1522], "Eight-row timing")
    need([v["cycles"] for v in single] == [5398, 4446], "One-row timing")
    for a, b in zip(multi[::2][:3], multi[1::2][:3], strict=True):
        need(a["output_sha256"] == b["output_sha256"], "Schedule changed output")
    need(single[0]["output_sha256"] == single[1]["output_sha256"] == multi[1]["output_sha256"],
         "Different spatial configurations")
    for test in multi+single:
        if not test["fault"]:
            d = test["ports"]
            need(d["read_a"] == 2304 and d["read_b"] == 4608, "Unexpected read traffic")
    first = block.forward(fixture(288, "original"))["y"]
    changed = block.forward(fixture(288, "suffix"))["y"]
    need(first[:128] == changed[:128] and first[128:] != changed[128:], "Causal prefix")
    return dict(schema="x288.r8.transactions.v1", sources={f: digest((ROOT/f).read_bytes())
                for f in SRC+["reference/block.py"]}, eight=multi, one=single)


def negative_controls():
    lines = split_trace(archive(1))[1]
    for tag in ("D", "W", "R", "BUS", "OUT", "END"):
        bad = lines.copy()
        idx = next(i for i, line in enumerate(lines) if line.startswith(tag+" "))
        toks = bad[idx].split()
        if tag == "END":
            toks[4] = "135"
        else:
            toks[-1] = f"{int(toks[-1], 16)^1:x}"
        bad[idx] = " ".join(toks)
        try:
            verify(bad, CASES[1], 1)
        except (ValueError, KeyError):
            continue
        raise ValueError(f"Undetected corrupted {tag}")
    for coeff in (-9, 8):
        data = fixture(288, "original")
        data["w2"][-1] = coeff
        try:
            pack(data)
        except ValueError:
            continue
        raise ValueError("Lossy packing")
    for d, mul, shift in [(181, 23173, 22), (127, 132105, 24)]:
        need(all((i*mul >> shift) == i//d for i in range(8*127**2+d//2+1)), "Reciprocal proof")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="Live serial, overlap, stalled, truncated and recovery")
    mode.add_argument("--full", action="store_true", help="Live 11 eight-unit and two single-unit tests")
    mode.add_argument("--capture", action="store_true", help="Replace both captured traces and metrics")
    args = parser.parse_args()
    if args.rtl or args.full or args.capture:
        for n in ([1] if args.rtl else [1, 0]):
            indices = [0, 1, 6, 9, 10] if args.rtl else list(range(len(group(n))))
            cases = [group(n)[i] for i in indices]
            with tempfile.TemporaryDirectory() as folder:
                compile_in(Path(folder), n)
                output = simulate(Path(folder), cases)
            observed = summarize(output, cases, n)
            if args.capture:
                save_trace(output, n)
            else:
                frozen = json.loads(RECORD.read_bytes())["eight" if n else "one"]
                need(observed == [frozen[i] for i in indices], "Live trace drift")
            print("PASS integrated RTL", len(cases), "frames with", 8 if n else 1, "math units")
    rows = record()
    negative_controls()
    if args.capture:
        RECORD.write_bytes((json.dumps(rows, indent=2)+"\n").encode())
    need(rows == json.loads(RECORD.read_bytes()), "Transaction record drift")
    print("PASS 13 full-system cases | arbitration, control, data, error, reset and trace integrity")


if __name__ == "__main__":
    main()
