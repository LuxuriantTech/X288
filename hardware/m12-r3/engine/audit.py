"""Audit the archived INT8 experiment, optionally repeating Icarus simulation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile

import oracle

ROOT = Path(__file__).resolve().parent
DESIGN, BENCH = "m12_chiplet.v", "tb_chiplet.sv"
R2_VECTORS = "5d8fa5c5f155f72e19d054b974ff5938fab7b23f25b9bb53c092ad62bca83812"
FIELDS = "id cycles reads writes peak stalls waits replies parity_faults bank_faults write_hold final_delay".split()
# Each control corrupts exactly one RTL source fragment in a temporary copy.
# Run one case per mutant. Require the intended bench diagnostic, never just
# a nonzero process exit or compilation failure.
CONTROLS = {
    "last_product": ("FLUSH: begin\n                acc <= acc + product;",
                     "FLUSH: begin\n                acc <= acc - product;", 1, "CPU mismatch"),
    "request_xor": ("out_parity <= ^", "out_parity <= ~^", 0, "request integrity"),
    "dirty_read": ("pick_write ? selected : 32'd0", "pick_write ? selected : 32'd1",
                   1, "dirty read payload"),
    "overwrite_stall": ("advance = !offering &&", "advance = (!offering || !req_ready) &&",
                        2, "offer changed while stalled"),
    "ignore_write_parity": ("fault <= rsp_error ||", "fault <= rsp_error || !out_write &&",
                            16, "completion mismatch"),
    "early_reply": ("if (pending && rsp_valid)", "if (pending)", 2, "reply ownership"),
    "early_completion": ("running && (&finished)", "running && (|finished)", 1, "undrained"),
    "reset_leak": ("req_valid = !reset && offering", "req_valid = offering", 0, "reset gating"),
    "bad_wrap": ("base_row + (sum >= 3)", "base_row + (sum > 3)", 3, "address out of frame"),
    "wrong_owner": ("reply <= owner;", "reply <= queued;", 1, "CPU mismatch"),
}


def require(ok, context):
    if not ok:
        raise ValueError(context)


def hashes():
    return {f: sha256((ROOT/f).read_text(encoding="ascii").encode("ascii")).hexdigest()
            for f in (DESIGN, BENCH, "oracle.py", "audit.py")}


def split_cases(payload):
    blocks = []
    for line in payload.splitlines(keepends=True):
        if b" " in line:
            blocks.append(bytearray())
        blocks[-1].extend(line)
    return list(map(bytes, blocks))


def validate_vectors(payload, cpu):
    """Decode packed little-endian pairs again, without using the generator's lists."""
    blocks = split_cases(payload)
    require(len(blocks) == len(cpu) == 20, "case count")
    require(sha256(b"".join(blocks[:12])).hexdigest() == R2_VECTORS, "R2 input regression")
    for idx, (name, kind, base, beats) in enumerate(oracle.CASES):
        lines = iter(blocks[idx].splitlines())
        header = [int(x, 16) for x in next(lines).split()]
        valid = base % 256 == 0 and base <= 143_999_983_616 and 1 <= beats <= 31
        mask = {3: 0x8000000080000020, 8: 0xffffffffffffffff, 9: 0x8000000100000001}.get(kind, 0)
        status = 1 if not valid else 2 if mask else 0
        require(header == [idx, kind, base, beats, status, mask], f"{name} descriptor")
        sums = []
        if valid:
            for core in range(64):
                expected = int(next(lines), 16)
                total = 0
                for _ in range(beats):
                    word = int(next(lines), 16).to_bytes(8, "little")
                    vals = [(x ^ 128) - 128 for x in word]
                    total += sum(vals[k] * vals[k+1] for k in range(0, 8, 2))
                require(expected == total % (1 << 64), f"{name} core {core} oracle")
                sums.append(total)
        require(next(lines, None) is None, f"{name} surplus input")
        require(cpu[name] == dict(base=base, beats=beats, status=status, failed_mask=f"{mask:016x}",
                                  cpu_sha256=sha256(str(sums).encode("ascii")).hexdigest()),
                f"{name} reference digest")
    # Exhaust every admissible step of the base-64 divide by three.
    for value in range(192):
        digit = value * 171 >> 9
        require((digit, (value-3*digit) % 4) == divmod(value, 3), "division digit")
    for first in range(3):
        for core in range(64):
            slot, stripe = divmod(core, 3)
            require((slot + int(first+stripe >= 3), (first+stripe) % 3) == divmod(first+core, 3),
                    "stripe arithmetic")


def parse_pass(line):
    tokens = line.split()
    require(tokens and tokens[0] == "PASS" and len(tokens) == len(FIELDS)+1, line)
    stats = {}
    for key, token in zip(FIELDS, tokens[1:]):
        require(re.fullmatch(key+r"=[0-9]+", token), line)
        stats[key] = int(token.partition("=")[2])
    return stats


def check(report):
    payload, cpu = oracle.generate()
    validate_vectors(payload, cpu)
    require(report["source_sha256_lf"] == hashes(), "archived source mismatch")
    require(report["stimulus_sha256"] == sha256(payload).hexdigest(), "input digest")
    require(report["cpu"] == cpu and report["seed"] == oracle.SEED, "reference mismatch")
    require(report["cores"] == 64 and report["groups"] == 3 and
            report["capacity_bytes"] == 144_000_000_000 == 3*report["group_bytes"], "configuration")
    require(report["iverilog"].startswith("Icarus Verilog version "), "simulator version")
    require(report["mutations_rejected"] == {k: v[3] for k, v in CONTROLS.items()}, "negative controls")
    runs, logs = report["simulation"], report["pass_log"]
    require(set(runs) == set(cpu) and len(logs) == len(cpu), "simulation coverage")
    for idx, (name, kind, _, beats) in enumerate(oracle.CASES):
        row = runs[name]
        require(parse_pass(logs[idx]) == row and row["id"] == idx, name+" log")
        require(all(type(x) is int and x >= 0 for x in row.values()), name+" counters")
        require(row["peak"] <= 3 and row["cycles"] <= 15000, name+" bounds")
        require(row["parity_faults"] == {3:1, 9:3}.get(kind, 0) and
                row["bank_faults"] == {3:2, 8:64}.get(kind, 0), name+" faults")
        require((row["write_hold"], row["final_delay"]) == ((219,41) if kind==9 else (0,0)),
                name+" write hazard")
        if kind in (0,4,5,6,7):
            observed = tuple(row[k] for k in ("cycles","reads","writes","replies","peak","stalls","waits"))
            expected = {0:(10,2,0,0,2,1,0), 4:(0,)*7, 5:(2,0,0,0,0,0,0),
                        6:(8,0,0,0,0,0,0), 7:(11,3,0,3,3,0,0)}[kind]
            require(observed == expected, name+" reset or rejection")
            continue
        reads, writes = {3:(62*beats+3,62), 8:(64,0)}.get(kind, (64*beats,64))
        require((row["reads"],row["writes"],row["replies"]) == (reads,writes,reads+writes),
                name+" transfer count")
        require(row["cycles"] >= 2*((reads+writes+2)//3) and row["peak"] >= 1, name+" service")
        if kind in (1,8):
            require(row["stalls"] == row["waits"] == 0 and row["peak"] == 3, name+" ideal")
            require(row["cycles"] == 11 + 2*22*(beats+1 if kind==1 else 1), name+" ideal cycles")
        else:
            require(row["stalls"] > 0 and row["waits"] > 0, name+" stress")
        require(row["stalls"] >= row["write_hold"] and row["waits"] >= row["final_delay"],
                name+" stall accounting")
    require(cpu["ideal"] == cpu["stall"] and runs["ideal"]["cycles"] < runs["stall"]["cycles"],
            "paired workloads")


def command(work, args, expected=None):
    run = subprocess.run(args, cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         timeout=180, text=True, errors="replace")
    if expected is not None:
        require(run.returncode and any("FATAL:" in line and expected in line for line in run.stdout.splitlines()),
                f"Expected bench failure '{expected}'\n{run.stdout[-600:]}")
    elif run.returncode or "FATAL:" in run.stdout or "ERROR:" in run.stdout:
        raise RuntimeError(run.stdout[-1000:])
    return run.stdout


def simulate(work, source, vectors, expected=None):
    (work/DESIGN).write_bytes(source.encode("ascii"))
    (work/"cases.txt").write_bytes(vectors)
    command(work, ["iverilog","-g2012","-Wall","-s","tb_chiplet","-o","sim.vvp",DESIGN,BENCH])
    return command(work, ["vvp","sim.vvp"], expected)


def live(work):
    vectors, cpu = oracle.generate()
    source = (ROOT/DESIGN).read_text(encoding="ascii")
    (work/BENCH).write_bytes((ROOT/BENCH).read_bytes())
    version = command(work, ["iverilog","-V"]).splitlines()[0]
    log = simulate(work, source, vectors)
    passed = [line for line in log.splitlines() if line.startswith("PASS ")]
    require(len(passed) == len(cpu), "missing cases")
    runs = {name:parse_pass(line) for name,line in zip(cpu,passed)}
    rejected = {}
    cases = split_cases(vectors)
    for name,(before,after,index,reason) in CONTROLS.items():
        require(source.count(before) == 1, name+" fragment")
        simulate(work, source.replace(before,after), cases[index], reason)
        rejected[name] = reason
        print("REJECT",name,reason,flush=True)
    report = dict(cores=64, groups=3, capacity_bytes=oracle.CAP, group_bytes=oracle.CAP//3,
                  seed=oracle.SEED, source_sha256_lf=hashes(), stimulus_sha256=sha256(vectors).hexdigest(),
                  iverilog=version, cpu=cpu, simulation=runs, pass_log=passed, mutations_rejected=rejected)
    check(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="run the bench and negative controls")
    parser.add_argument("--output", type=Path, help="write new live evidence to a non-existing path")
    args = parser.parse_args()
    if args.output and not args.rtl:
        parser.error("--output requires --rtl")
    if not args.output:
        archive = json.loads((ROOT/"results.json").read_text(encoding="ascii"))
        check(archive)
        print("PASS INT8 archive, 20 cases including the 12 original R2 vectors")
    if args.rtl:
        with tempfile.TemporaryDirectory(prefix="m12-int8-") as work:
            fresh = live(Path(work))
        if args.output:
            with args.output.open("xb") as out:
                out.write((json.dumps(fresh,indent=2)+"\n").encode("ascii"))
        else:
            require(fresh["pass_log"] == archive["pass_log"], "live simulation drift")
        print("PASS live INT8 RTL, 64 engines, 20 cases, 10 negative controls")


if __name__ == "__main__":
    main()
