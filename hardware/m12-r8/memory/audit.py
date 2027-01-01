"""Check the bank evidence. Add --rtl to compile and exercise both arbiters."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
MACRO = "RM_IHPSG13_1P_512x32_c2_bm_bist.v"
BASE = "RM_IHPSG13_1P_core_behavioral_bm_bist.v"
MANIFEST_HASH = "7580eb2c90f59f036e11ad8529442ac11bf4f5134b282ccab95349129c72608c"
SEED = 0x28812008


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources():
    manifest = (MODELS / "provenance.json").read_bytes()
    require(sha(manifest) == MANIFEST_HASH, "unexpected IHP provenance")
    info = json.loads(manifest)
    for name in (BASE, MACRO, "LICENSE"):
        raw = (MODELS / name).read_bytes()
        meta = info["files"][name]
        require(len(raw) == meta["bytes"] and sha(raw) == meta["sha256"],
                f"IHP file mismatch: {name}")
    files = ("m12_bank.v", "tb_bank.sv", "audit.py", "models/provenance.json")
    return {f: sha((ROOT / f).read_bytes()) for f in files}


def vectors(fair):
    """Drive held requests and predict the port response with a rotating queue."""
    state = SEED

    def rand():
        nonlocal state
        state ^= (state << 13) & 0xFFFFFFFF
        state ^= state >> 17
        state ^= (state << 5) & 0xFFFFFFFF
        return state

    words = [None] * 512
    order = [0, 1, 2]
    pending = [None] * 3
    waits = [0] * 3
    longest = [0] * 3
    grants = [0] * 3
    reads = writes = resets = idle = 0
    coverage = set()
    rows = []

    def step(offered, reset=False):
        nonlocal reads, writes, resets, idle
        valid = write = addr = din = ack = data = 0
        for i, request in enumerate(offered):
            require(reset or pending[i] is None or request == pending[i],
                    "test driver withdrew a stalled transaction")
            if request is not None:
                valid |= 1 << i
            # Also drive inactive slices to catch unintended cross-source coupling.
            w, a, d = request if request is not None else (1, 511 - i, 0xDEAD0000 + i)
            write |= w << i
            addr |= a << (9 * i)
            din |= d << (32 * i)
        if reset:
            resets += 1
            order[:] = [0, 1, 2]
        else:
            coverage.add((order[0], valid))
            if valid:
                i = next(j for j in order if offered[j] is not None)
                ack = 1 << i
                grants[i] += 1
                w, a, d = offered[i]
                if w:
                    words[a] = d
                    writes += 1
                else:
                    data = words[a]
                    require(data is not None, "test attempted an uninitialized read")
                    reads += 1
                if fair:
                    k = order.index(i) + 1
                    order[:] = order[k:] + order[:k]
            else:
                idle += 1
        for i in range(3):
            pending[i] = None if reset or ack & (1 << i) else offered[i]
            waits[i] = waits[i] + 1 if pending[i] is not None else 0
            longest[i] = max(longest[i], waits[i])
        rows.append(f"{int(reset)} {valid:x} {write:x} {addr:07x} {din:024x} {ack:x} {data:08x}\n")

    def restart():
        step([(1, 0, 0xBAD00000 + i) for i in range(3)], reset=True)

    def single(i, transaction):
        jobs = [None] * 3
        jobs[i] = transaction
        step(jobs)

    restart()
    for a in range(512):
        single(a % 3, (1, a, (a * 0x9E3779B1 + 1) & 0xFFFFFFFF))
    for a in range(511, -1, -1):
        single((a + 1) % 3, (0, a, 0))
    # Immediate read-after-write across sources, then reset during active writes.
    for i, value in enumerate((0, 0xFFFFFFFF, 0xAA55CC33)):
        single(i, (1, 0, value))
        single((i + 1) % 3, (0, 0, 0))
    restart()
    single(2, (0, 0, 0))
    step([None] * 3)

    # Reach every combination of priority and request mask, including idle.
    for first in range(3):
        for mask in range(8):
            restart()
            single((first + 2) % 3, (0, 0, 0))
            step([(0, i, 0) if mask & (1 << i) else None for i in range(3)])
            while any(pending):
                step(pending.copy())

    restart()
    before = grants.copy()
    for _ in range(3072):
        step([pending[i] or (0, i, 0) for i in range(3)])
    saturation = [a - b for a, b in zip(grants, before)]
    require(saturation == ([1024] * 3 if fair else [3072, 0, 0]), "saturation")

    restart()
    for t in range(12000):
        if t and t % 997 == 0:
            restart()
        offered = pending.copy()
        for i in range(3):
            chance, op, address, value = rand(), rand(), rand(), rand()
            if offered[i] is None and (chance & 7) < 4:
                # A hot 8-word subset increases same-word conflicts.
                offered[i] = (op & 1, address & (7 if op & 2 else 511), value)
        step(offered)
    while any(pending):
        step(pending.copy())
    for a in range(512):
        single((a + 2) % 3, (0, a, 0))
    step([None] * 3)
    require(len(coverage) == (24 if fair else 8), "missing arbitration cases")
    require(not fair or max(longest) <= 2, "fair arbitration exceeded two bypasses")
    require(reads + writes + idle + resets == len(rows), "cycle accounting")
    trace = "".join(rows).encode("ascii")
    stats = dict(cycles=len(rows), reads=reads, writes=writes, resets=resets,
                 idle=idle, grants=grants, saturation_grants=saturation,
                 max_consecutive_bypasses=longest, priority_mask_cases=len(coverage),
                 trace_sha256=sha(trace))
    return trace, stats


def replay(fair, trace, cycles):
    with tempfile.TemporaryDirectory(prefix="m12-bank-") as tmp:
        (Path(tmp) / "vectors.txt").write_bytes(trace)
        args = ["iverilog", "-g2012", "-Wall", "-DFUNCTIONAL", "-s", "tb_bank",
                f"-Ptb_bank.FAIR={fair}", "-o", "sim.vvp", ROOT / "tb_bank.sv",
                ROOT / "m12_bank.v", MODELS / MACRO, MODELS / BASE]
        subprocess.run(args, cwd=tmp, check=True, timeout=90)
        result = subprocess.run(["vvp", "-N", "sim.vvp", f"+cycles={cycles}"],
                                cwd=tmp, check=True, timeout=90, text=True,
                                stdout=subprocess.PIPE)
        passed = f"PASS m12_bank FAIR={fair} cycles={cycles}"
        require(result.stdout.splitlines().count(passed) == 1, result.stdout)
        return passed


def report(rtl):
    record = dict(sha256=sources(), seed=hex(SEED), modes={})
    for fair in (1, 0):
        trace, stats = vectors(fair)
        expected = f"PASS m12_bank FAIR={fair} cycles={stats['cycles']}"
        stats["simulator_result"] = replay(fair, trace, stats["cycles"]) if rtl else expected
        record["modes"][str(fair)] = stats
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run iverilog and vvp")
    args = parser.parse_args()
    saved = json.loads((ROOT / "verified.json").read_bytes())
    require(saved == report(args.rtl), "bank evidence differs from verified.json")
    print("PASS m12_bank sources, model hashes and reference traces" +
          (" + two RTL simulations" if args.rtl else " (RTL replay skipped)"))


if __name__ == "__main__":
    main()
