"""Generate independent sparse memory and signed-lane traces, then run Icarus."""
import argparse
import json
from pathlib import Path
import random
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RTL = HERE.parent / "rtl"
MIB = 1 << 20
MASK = (1 << 64) - 1


def physical(address, stacks, gib):
    # Derive the physical position by draining whole rounds of quadrant stripes.
    stripe, inside = divmod(address, 2 * MIB)
    group, quadrant = divmod(stripe, 4)
    line, within = divmod(group * 2 * MIB + inside, 256)
    row, slot = divmod(line, stacks)
    local = row * 256 + within
    if local >= gib << 30:
        raise ValueError("outside stack")
    return ((quadrant * stacks + slot) << 36) | local


def lanes(x):
    return [int.from_bytes(x.to_bytes(8, "little")[i:i+2], "little", signed=True)
            for i in range(0, 8, 2)]


def pack(values):
    return int.from_bytes(b"".join(v.to_bytes(2, "little", signed=True) for v in values), "little")


def fields(*pairs):
    result = width = 0
    for value, n in pairs:
        result = (result << n) | (value & ((1 << n) - 1))
        width += n
    return f"{result:0{(width + 3) // 4}x}"


def vectors(folder, s, c):
    limit = (4 * s * c) << 30
    rng = random.Random(288000 + s * 100 + c)
    initial, memory = {}, {}
    descriptors, trace = [], []
    counts = dict(dot_commands=0, update_commands=0, invalid_commands=0, error_commands=0,
                  successful_write_beats=0, saturated_lanes=0, readback_commands=0)
    stacks_seen = set()

    def load(addr):
        if addr not in memory:
            value = rng.getrandbits(64)
            if addr % 256 == 0:
                value = pack([-32768, 32767, -32768, 32767])
            initial[addr] = memory[addr] = value
        return memory[addr]

    def command(op, a, b, d, n, scale=0, invalid=False, fail=None, readback=False):
        start = len(trace)
        answer = 1 if invalid else 2 if fail else 0
        if invalid:
            counts["invalid_commands"] += 1
        else:
            counts["update_commands" if op else "dot_commands"] += 1
            counts["readback_commands"] += int(readback)
            counts["error_commands"] += int(fail is not None)
            total = 0
            for i in range(n):
                vals = []
                for name, addr in (("a", a + i*8), ("b", b + i*8)):
                    failed = fail == (name, i)
                    value = load(addr)
                    trace.append((False, failed, addr, value))
                    vals.append(lanes(value))
                    if failed:
                        break
                if failed:
                    break
                if op:
                    raw = [x - scale * y for x, y in zip(*vals)]
                    clipped = [min(32767, max(-32768, x)) for x in raw]
                    counts["saturated_lanes"] += sum(x != y for x, y in zip(raw, clipped))
                    value = pack(clipped)
                    addr = d + i*8
                else:
                    total += sum(x * y for x, y in zip(*vals))
                    if i + 1 < n:
                        continue
                    value, addr = total & MASK, d
                load(addr)
                failed = fail == ("w", i)
                trace.append((True, failed, addr, value))
                if failed:
                    break
                memory[addr] = value
                counts["successful_write_beats"] += 1
        descriptors.append(fields((op, 2), (a, 41), (b, 41), (d, 41), (n, 16), (scale, 16),
                                  (answer, 2), (start, 16), (len(trace) - start, 16)))

    high = [limit - 8*MIB + i*2*MIB for i in range(4)]
    # Streams own disjoint vectors. Read-after-write rounds wait for all four completions.
    for q, h in enumerate(high):
        command(0, h, h + 8192, h + 16384, 169 + q)
    for q, h in enumerate(high):
        command(1, h, h + 8192, h, 169 + q, (-32768, -1, 2, 32767)[q])
    for q, h in enumerate(high):
        command(0, h, h + 8192, limit - (q + 1)*8, 169 + q, readback=True)
    for q, h in enumerate(high):
        command(0, limit - (q + 1)*8, h + 16384, h + 17000, 1, readback=True)
    # Cross 2 MiB quadrant boundaries while alternating reads and writes.
    for q, h in enumerate(high):
        command(q % 2, (q + 1)*2*MIB - 40, h + 32768, h + 65536, 13 + q, -3)
    for q, h in enumerate(high):
        command(1, h + 80000, h + 90000, h + 100000, 7, 4,
                fail=(("a", 0), ("b", 1), ("w", 2), None)[q])
    for q, h in enumerate(high):
        command(0, h + 100000, h + 90000, h + 120000, 7, readback=True)
    for args in [(0, limit, 0, 8, 1), (0, 0, limit-8, 0, 2), (1, 0, 64, limit-8, 2),
                 (0, 0, 64, limit, 1), (0, 3, 64, 32, 1), (3, 0, 64, 32, 1),
                 (1, 0, 64, 8, 2), (1, 0, 64, 24, 0),
                 (0, (1 << 41)-8, 64, 32, 65535), (1, 0, 64, 72, 2),
                 (0, 0, 65, 24, 1), (1, 0, 64, 17, 1)]:
        command(*args, invalid=True)
    for q, h in enumerate(high):
        command(1, h, h + 8192, h + 8192, q + 1, -2)
    for q, h in enumerate(high):
        command(0, h + 8192, h, h + 160000, q + 1, readback=True)

    def write(name, rows):
        (folder / name).write_text("\n".join(rows) + "\n", encoding="ascii")

    keys = sorted((physical(a, s, c), a) for a in memory)
    assert len({k for k, _ in keys}) == len(memory)
    assert len(trace) < 65536
    write("words.hex", [fields((key, 41), (initial[a], 64), (memory[a], 64)) for key, a in keys])
    write("desc.hex", descriptors)
    requests = []
    for wr, err, addr, word in trace:
        key = physical(addr, s, c)
        stacks_seen.add(key >> 36)
        requests.append(fields((wr, 1), (err, 1), (addr, 41), (key, 41), (word, 64)))
    assert stacks_seen == set(range(4 * s))
    write("trace.hex", requests)
    write("case.svh", [f"localparam integer S={s}, C={c}, ROUNDS={len(descriptors)//4}, "
                       f"WORDS={len(keys)}, TRANSFERS={len(trace)};"])
    return dict(stacks_per_quadrant=s, gib_per_stack=c, capacity_gib=4*s*c,
                distinct_stack_ids=len(stacks_seen), sparse_words=len(keys),
                max_byte_address=max(memory)+7, descriptors=len(descriptors), **counts)


def run(folder, s, c):
    result = vectors(folder, s, c)
    sources = [RTL / "x288_hbm_map.sv", RTL / "x288_vector.sv",
               HERE / "x288_cluster.sv", HERE / "tb_cluster.sv"]
    subprocess.run(["iverilog", "-g2012", "-Wall", "-s", "tb_cluster", "-o", "sim", *sources],
                   cwd=folder, check=True, timeout=30)
    sim = subprocess.run(["vvp", "sim"], cwd=folder, capture_output=True, text=True, timeout=60)
    if sim.returncode or not sim.stdout.startswith("PASS "):
        raise RuntimeError(sim.stdout + sim.stderr)
    metrics = dict(t.split("=") for t in sim.stdout.splitlines()[0].split()[1:])
    result.update({k: int(v) for k, v in metrics.items()})
    if result["completions"] != result["descriptors"] or result["writes"] != result["successful_write_beats"] + 1:
        raise ValueError("independent descriptor or write count mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--check", type=Path, help="Compare a rerun against saved evidence")
    args = parser.parse_args()
    evidence = dict(schema="x288-cluster-v1", cores=4, max_outstanding=1, variants=[])
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    for s, c in ((3, 48), (5, 64)):
        with tempfile.TemporaryDirectory(dir=args.scratch) as tmp:
            evidence["variants"].append(run(Path(tmp), s, c))
    if args.check and json.loads(args.check.read_text(encoding="utf-8")) != evidence:
        raise ValueError("regenerated results differ from the saved evidence")
    output = json.dumps(evidence, indent=2)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8", newline="\n")
    print(output)


if __name__ == "__main__":
    main()
