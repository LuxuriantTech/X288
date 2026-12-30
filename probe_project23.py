"""Paired device tests for the four 8B linear projections, independent of weights."""

from hashlib import sha256
from pathlib import Path
import argparse
import json
import re
from statistics import median

SHAPES = ((6144, 4096), (4096, 4096), (24576, 4096), (4096, 12288))
SEED = 220043


def verify(data):
    from audit import valid, positive

    valid(data["dispatches"] == dispatch_check(), "Unexpected CUDA draft outputs")
    valid(data["seed"] == SEED and len(data["rows"]) == 24, "Projection grid")
    cases = [(m, k, b, bits) for m, k in SHAPES for b in (2, 4, 8) for bits in (16, 32)]
    for row, (m, k, b, bits) in zip(data["rows"], cases):
        valid(
            (row["m"], row["k"], row["width"], row["bits"]) == (m, k, b, bits), "Wrong projection"
        )
        valid(
            row["base"] == row["aligned"] and re.fullmatch(r"[a-f0-9]{64}", row["base"]),
            "Projection output differs",
        )
        valid(row["threads"] == (128 if b == 8 and m > 4096 else 256), "Wrong launch")
        for times in (row["base_us"], row["aligned_us"]):
            valid(len(times) == 8 and all(positive(t) for t in times), "Invalid timing")
    return [
        dict(
            m=r["m"],
            k=r["k"],
            width=r["width"],
            baseline=round(median(r["base_us"]), 3),
            aligned=round(median(r["aligned_us"]), 3),
        )
        for r in data["rows"]
        if r["bits"] == 16
    ]


def dispatch_check(g=None):
    """Compare entire buffers, including untouched headers and guards, against CPU replay."""
    from draft23 import gpu_table, _table
    from trace23 import _proposals
    from struct import pack
    from random import Random

    digest = sha256()
    if g is not None:
        import numpy as np

        blob = gpu_table()
        table = g.upload(np.frombuffer(blob, dtype="<u4"))
        ctrl = g.alloc((2320 + 24) * 4)
        kernels = {
            b: g.launch("propose23", 1, 256, ctrl, b, 24, table, len(blob) // 40) for b in (2, 4, 8)
        }
    rng = Random(SEED)
    keys = sorted(k for k in _table() if k)
    allowed = [k for k in keys if _table()[k][0] and k[-1] not in k[:-1]]
    histories = [
        [0],
        [151935],
        [42] * 2312,
        [31, 22] * 418,
        [0, 1, 1, 2, 1, 0, 1],
        [7, 2, 7, 3, 7, 4, 7],
        list(range(2312)),
        list(range(256)) * 8,
    ]
    histories.extend(list(k) for k in rng.sample(keys, 248))
    histories.extend([k[-1], 151935, *k] for k in rng.sample(allowed, 128))
    for n in range(128):
        items = [rng.randrange(32) for i in range(230 + n)]
        histories.append(items + items[-(1 + n % 25) :])
    overridden = 0
    count = 0
    for history in histories:
        for b in (2, 4, 8):
            overlap, guesses, override = _proposals(history, b, "nova")
            overridden += int(override)
            command = [len(history) - 1] + [0] * 15 + history + [-1] * 8
            if g is not None:
                g.write(ctrl, np.array(command, dtype="<i4"))
                kernels[b]()
                actual = g.read(ctrl, (len(command),), np.int32)
            command[7] = overlap
            start = 16 + len(history)
            command[start : start + b - 1] = guesses
            expected = pack("<" + "i" * len(command), *command)
            if g is not None and actual.tobytes() != expected:
                raise ArithmeticError(f"Device proposal diverged at {count}")
            digest.update(expected if g is None else actual.tobytes())
            count += 1
    return dict(count=count, overrides=overridden, sha256=digest.hexdigest())


def run():
    from device import GPU
    import numpy as np

    rng = np.random.default_rng(SEED)
    with GPU() as g:
        rows = []
        for m, k in SHAPES:
            w = g.upload(rng.integers(0, 256, (m, k // 2), np.uint8))
            s = g.upload(rng.uniform(0.0001, 0.02, (m, k // 32)).astype("e"))
            x = g.upload(rng.standard_normal((8, k)).astype("e"))
            y = g.alloc(8 * m * 4)
            for b in (2, 4, 8):
                threads = 128 if b == 8 and m > 4096 else 256
                for bits in (16, 32):
                    row = dict(
                        m=m, k=k, width=b, bits=bits, threads=threads, base_us=[], aligned_us=[]
                    )
                    ops = {}
                    for key, name, t in (("base", "many", 64), ("aligned", "aligned", threads)):
                        op = g.launch(
                            f"{name}_{b}_4", m * 32 // t, t, w, s, x, y, m, k, int(bits == 32)
                        )
                        g.poison(y, 8 * m * 4)
                        op()
                        result = g.read(y, (b, m), np.float32 if bits == 32 else np.float16)
                        if not np.isfinite(result).all():
                            raise ArithmeticError("Non-finite projection")
                        row[key] = sha256(result.tobytes()).hexdigest()
                        ops[key] = op
                        g.time_us([op], 10)
                    for i in range(8):
                        for key in ("base", "aligned") if i % 2 == 0 else ("aligned", "base"):
                            row[key + "_us"].append(g.time_us([ops[key]], 40))
                    rows.append(row)
        return dict(device=g.info["device"], seed=SEED, rows=rows, dispatches=dispatch_check(g))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    data = run()
    print(verify(data))
    args.out.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
