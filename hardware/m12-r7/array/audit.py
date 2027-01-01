"""Verify the deterministic 256-lane regression or rerun it with Icarus."""
import argparse
from hashlib import sha256, shake_256
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
R5 = {
    "m12_bf16_mac.v": "104598741b0e308bd3920ad65ea32b4b9453cc149ab3cd1483b09636a410ddae",
    "m12_core.v": "61e721196635f62a69e0b04b9ab3ba1441d2a5bef027da798898c3ed5804ea59",
    "LICENSE": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    "NOTICE": "f6c67bb94135e356a7604716dd20a0fed67291dda69a026e8b1d395cdbdd8df7",
}
# (beats, blocked response cycles, special case)
CASES = [(1, 0, "extremes"), (2, 1, ""), (7, 5, ""), (16, 0, ""),
         (3, 0, "reset_busy"), (1, 3, ""), (31, 2, ""), (32, 9, ""),
         (2, 4, "reset_held"), (1, 0, "missing_first"), (3, 2, "repeat_first"),
         (33, 1, "too_long"), (3, 2, "bad_middle"), (2, 4, "bad_last"), (4, 0, "")]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def hashes():
    for path, digest in R5.items():
        require(sha256((ROOT / "r5" / path).read_bytes()).hexdigest() == digest,
                "Changed R5 dependency " + path)
    return {f: sha256((ROOT / f).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for f in ("m12_array.sv", "tb.sv", "audit.py")}


def signed(byte):
    return byte - 256 if byte >= 128 else byte


def reference():
    """Generate deterministic pseudorandom signed bytes and a scalar oracle."""
    lines, replies = [str(len(CASES))], []
    counters = dict(cycles=10, dots=0, loads=0, blocked_in=0, blocked_out=0, replies=0)
    for v, (n, stall, mode) in enumerate(CASES):
        abort = {"reset_busy": 1, "reset_held": 2}.get(mode, 0)
        lines.append(f"{n} {stall} {abort}")
        counters["loads"] += 256
        counters["blocked_out"] += stall
        counters["cycles"] += stall + (1 if abort == 1 else 5)
        sums = [0] * 256
        for t in range(n):
            buf = shake_256(f"X288-R7/{v}/{t}".encode()).digest(1025)
            a, b = buf[:512], buf[512:1024]
            if mode == "extremes":
                a = bytes.fromhex("808080807f7f00ff") * 64
                b = bytes.fromhex("80807f7f7f7f7f80") * 64
            gap = buf[-1] % 7 if v and t else 0
            first = (t == 0 and mode != "missing_first") or (t == 1 and mode == "repeat_first")
            corrupt = mode in ("bad_middle", "bad_last") and t == 1
            # DOT2 opcode contributes one set bit. Inject its opposite parity.
            pin = sum(bin(x).count("1") for x in a[-2:] + b[-2:]) % 2 if corrupt else 2
            lines.append(f"{gap} {int(first)} {pin} {a[::-1].hex()} {b[::-1].hex()}")
            wait = 4 if t == 0 else max(0, 3-gap)
            counters["cycles"] += gap + wait + 1
            counters["blocked_in"] += wait
            counters["dots"] += 256
            for lane in range(256):
                if corrupt and lane == 255:
                    # A parity failure returns zero and suppresses this write.
                    if t == n-1:
                        sums[lane] = 0
                    continue
                for k in (2*lane, 2*lane+1):
                    sums[lane] += signed(a[k]) * signed(b[k])
        if not abort:
            fault = mode not in ("extremes", "")
            data = "".join(f"{x & 0xffffffff:08x}" for x in reversed(sums))
            replies.append(f"{int(fault)} {data}")
            counters["replies"] += 1
    return "\n".join(lines) + "\n", replies, counters


def simulate(stimulus):
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "stimulus.txt").write_bytes(stimulus.encode("ascii"))
        rtl = [ROOT / "r5" / f for f in R5 if f.endswith(".v")]
        for cmd in (["iverilog", "-g2012", "-s", "tb_array", "-o", "sim", *rtl,
                     ROOT / "m12_array.sv", ROOT / "tb.sv"], ["vvp", "sim"]):
            p = subprocess.run(cmd, cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               encoding="utf-8", errors="replace", timeout=600)
            require(p.returncode == 0, p.stdout[-1200:])
        replies = [s[7:] for s in p.stdout.splitlines() if s.startswith("RESULT ")]
        summary = [s for s in p.stdout.splitlines() if s.startswith("PASS ")]
        require(len(summary) == 1, "Missing PASS: " + p.stdout[-400:])
        return replies, {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", summary[0])}


def audit(rtl):
    sources = hashes()
    stimulus, replies, counters = reference()
    if rtl:
        actual, measured = simulate(stimulus)
        require(measured == counters, f"Observed {measured}, expected {counters}")
        require(len(actual) == len(replies), "Unexpected number of replies")
        for i, (a, b) in enumerate(zip(actual, replies)):
            require(a == b, f"Reply {i} mismatch: got {a[:50]}, expected {b[:50]}")
        replies, counters = actual, measured
    return dict(sources=sources, counters=counters, fault_replies=sum(r[0]=="1" for r in replies),
                stimulus_sha256=sha256(stimulus.encode()).hexdigest(),
                replies_sha256=sha256("\n".join(replies).encode()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rtl", action="store_true", help="compile and run all 256 cores")
    args = parser.parse_args()
    result = audit(args.rtl)
    require(result == json.loads((ROOT / "results.json").read_text(encoding="ascii")),
            "Captured array evidence differs")
    print("PASS array", "RTL" if args.rtl else "offline", result["counters"])
