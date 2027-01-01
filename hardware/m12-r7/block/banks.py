"""Read-side design study. Address and data replay, outside the timed SystemVerilog."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model import block

# Each source is viewed as rows of signed-byte pairs. A and B have independent ports.
OPS = [
    ("q", "n1", "wq", 16, 16), ("k", "n1", "wk", 16, 16),
    ("v", "n1", "wv", 16, 16), ("scores", "q", "k", 4, 181),
    ("ctx", "prob", "vt", 4, 127), ("proj", "ctx", "wo", 16, 32),
    ("up0", "n2", "w1", 16, 16), ("up1", "n2", "w1", 16, 16),
    ("down", "act", "w2", 32, 32),
]


def need(value, message):
    if not value:
        raise ValueError(message)


def table(values, width, layout):
    """Populate a separate banked address space for one operand."""
    cells, loc = {}, {}
    for i in range(len(values)//2):
        row, col = divmod(i, width)
        key = (i % 32, i//32) if layout == "linear" else ((row+col) % 32, row//32*width+col)
        need(key not in cells, "Aliased bank address")
        cells[key] = tuple(values[2*i:2*i+2])
        loc[row, col] = key
    return cells, loc


def fetch(bank, rows, col):
    cells, loc = bank
    addresses = [loc[row, col] for row in rows]
    unique = set(addresses)
    requested = Counter(b for b, _ in unique)
    # Broadcast repeated addresses once. Different offsets in one bank serialize.
    values = {address: cells[address] for address in unique}
    return [values[k] for k in addresses], 2*len(unique), max(requested.values())


def simulate(seed, layout):
    data = block.inputs(seed)
    tensors = block.forward(data)
    mem = {**data, **tensors}
    mem["vt"] = [tensors["v"][32*t+d] for d in range(32) for t in range(8)]
    operations = []
    for op, left, right, count, scale in OPS:
        a, b = [table(mem[key], count, layout) for key in (left, right)]
        rows_a, rows_b, expect = [], [], []
        for lane in range(256):
            token, channel = divmod(lane, 32)
            head, key = divmod(channel, 8)
            row = token*4+head if op in ("scores", "ctx") else token
            out = key*4+head if op == "scores" else channel+32*(op == "up1")
            rows_a.append(row)
            rows_b.append(out)
            if op.startswith("up"):
                expect.append(tensors["up"][64*token+out])
            else:
                expect.append(tensors[op][lane])
        total, service, worst = 0, 0, 0
        acc = [0]*256
        for col in range(count):
            x, nx, ax = fetch(a, rows_a, col)
            y, ny, by = fetch(b, rows_b, col)
            total += nx+ny
            service += max(ax, by)
            worst = max(worst, ax, by)
            for i, ((x0, x1), (y0, y1)) in enumerate(zip(x, y, strict=True)):
                acc[i] += x0*y0+x1*y1
        found = [block.rdiv(v, scale) for v in acc]
        if op != "scores":
            found = list(map(block.clip, found))
        need(found == expect, (layout, seed, op))
        operations.append(dict(op=op, beats=count, distinct_bytes=total, service_rounds=service,
                               peak_per_bank=worst))
    return dict(operations=operations, service_rounds=sum(x["service_rounds"] for x in operations),
                distinct_bytes=sum(x["distinct_bytes"] for x in operations))


def build():
    results = {"seeds": list(block.SEEDS), "banks_per_operand": 32, "read_bits": 16,
               "lane_bytes": 136*256*4}
    for layout in ("linear", "skew"):
        rows = [simulate(seed, layout) for seed in block.SEEDS]
        need(all(x == rows[0] for x in rows), "Input-dependent addresses")
        need(rows[0]["distinct_bytes"] == 11264, "Incorrect source count")
        results[layout] = rows[0]
    need(results["skew"]["service_rounds"] == 136, "Unexpected read conflict")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    record = Path(__file__).with_suffix(".json")
    result = build()
    if args.write:
        record.write_bytes((json.dumps(result, indent=2)+"\n").encode())
    need(result == json.loads(record.read_bytes()), "Bank replay mismatch")
    print("PASS read-side model | linear", result["linear"]["service_rounds"],
          "| skew", result["skew"]["service_rounds"], "service rounds | 11 KiB")
