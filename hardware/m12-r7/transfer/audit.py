"""Rebuild one R7 frame and verify the loader and R6 reference traces."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RECORD = HERE / "results.json"
R6 = [*sorted((HERE / "reference").rglob("*.v")),
      *(ROOT / "array/r5" / f for f in ("m12_core.v", "m12_bf16_mac.v"))]
R7 = [HERE / "m12_loader.sv"]
CASES = ("clean", "stalled", "early_first", "early_64", "missing_last",
         "reset_pending", "reset_final")
FIELDS = ("cycles", "accepted", "writes", "write_stalls", "input_blocked",
          "input_bubbles", "done", "fault")


def frames():
    tensors = runpy.run_path(str(ROOT / "model/block.py"))["inputs"](288)
    x = bytes(v & 255 for v in tensors["x"])
    w = [v for k in ("wq", "wk", "wv", "wo", "w1", "w2") for v in tensors[k]]
    if len(x) != 256 or len(w) != 8192 or min(w) < -4 or max(w) > 4:
        raise ValueError("unexpected fixture")
    packed = bytes((a & 15) | ((b & 15) << 4) for a, b in zip(w[::2], w[1::2]))
    if [((b >> s) & 15 ^ 8) - 8 for b in packed for s in (0, 4)] != w:
        raise ValueError("signed nibble round trip")
    return {"int8": x + bytes(v & 255 for v in w), "int4_weights": x + packed}


def stall_model(n):
    # Independent one-slot queue. Offer persists until accepted.
    t = sent = committed = stalls = blocked = bubbles = tail = 0
    offer = False
    while committed < n:
        offer = offer or t % 11 not in (2, 3)
        ready = t % 7 > 1 and t % 53 > 4
        if sent == n and tail < 9:
            ready = False
            tail += 1
        if committed < sent:
            if ready:
                committed += 1
            else:
                stalls += 1
        if not offer:
            bubbles += 1
        elif sent < n and sent == committed:
            sent += 1
            offer = False
        else:
            blocked += 1
        t += 1
    return [t, sent, committed, stalls, blocked, bubbles, 1, 0]


def check(n, loader, reference):
    predicted = [[n + 1, n, n, 0, 1, 0, 1, 0], stall_model(n),
                 [1, 1, 0, 0, 0, 0, 0, 1], [64, 64, 63, 0, 0, 0, 0, 1],
                 [n, n, n - 1, 0, 0, 0, 0, 1], [23, 22, 21, 1, 1, 0, 0, 0],
                 [n + 1, n, n - 1, 1, 1, 0, 0, 0]]
    expected = {key: dict(zip(FIELDS, row)) for key, row in zip(CASES, predicted)}
    if loader != expected:
        raise ValueError(f"{n} words, loader mismatch: {loader}")
    if reference != {"writes": n, "write_cycles": 5*n, "reads": n, "read_cycles": 5*n}:
        raise ValueError(f"{n} words, R6 mismatch: {reference}")


def run(d, top, sources, n, label):
    subprocess.run(["iverilog", "-g2012", "-DFUNCTIONAL", "-s", top,
                    f"-P{top}.WORDS={n}", "-o", "sim", *sources, HERE / (top + ".sv")],
                   cwd=d, check=True, timeout=120)
    result = subprocess.run(["vvp", "sim"], cwd=d, text=True, timeout=120,
                            stdout=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(result.stdout[-1500:])
    rows = [list(map(int, line.split()[1:])) for line in result.stdout.splitlines()
            if line.startswith(label + " ")]
    if sorted(row[0] for row in rows) != list(range(7 if label == "LOADER" else 2)):
        raise ValueError(f"unexpected {label} records")
    return sorted(rows)


def replay(data):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        n = len(data) // 4
        (d / "words.hex").write_bytes("".join(
            data[i:i+4][::-1].hex() + "\n" for i in range(0, len(data), 4)).encode())
        rows = run(d, "tb_loader", R7, n, "LOADER")
        if any(len(r) != 1 + len(FIELDS) for r in rows):
            raise ValueError("loader trace format")
        loader = {CASES[i]: dict(zip(FIELDS, values)) for i, *values in rows}
        (_, writes, wc), (_, reads, rc) = run(d, "tb_reference", R6, n, "REFERENCE")
        return loader, dict(writes=writes, write_cycles=wc, reads=reads, read_cycles=rc)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rtl", action="store_true", help="replay both RTL benches")
    p.add_argument("--capture", action="store_true", help="replay and replace results.json")
    args = p.parse_args()
    live = args.rtl or args.capture
    saved = {} if args.capture else json.loads(RECORD.read_bytes())
    result = dict(seed=288, word_bits=32, frames={})
    for kind, data in frames().items():
        n = len(data) // 4
        if live:
            loader, ref = replay(data)
        else:
            old = saved["frames"][kind]
            loader, ref = old["r7_loader"], old["r6_host"]
        check(n, loader, ref)
        result["frames"][kind] = dict(bytes=len(data), words=n,
            sha256=hashlib.sha256(data).hexdigest(), r6_host=ref, r7_loader=loader)
    if args.capture:
        RECORD.write_bytes((json.dumps(result, indent=2) + "\n").encode())
    elif saved != result:
        raise ValueError("fixture or result mismatch")
    print("Transfer PASS", "live RTL" if live else "saved evidence",
          "| 2112 + 1088 words | 14 loader cases | 3200 R6 writes and 3200 reads")


if __name__ == "__main__":
    main()
