"""Ordered reference jobs for the R3 memory-backed dot product."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from oracle import fused

LAST = 48_000_000_000 - 256
MASK = (1 << 64)-1
ONE = 0x3f80


def fp_word(a, b, c, d):
    return a | b << 16 | c << 32 | d << 48


def signed(x, n):
    return x - (1 << n) if x >> (n-1) else x


def evaluate(base, beats, bf, words, fault, target):
    if base % 256 or base > LAST or not beats:
        return 0, 0, 0, 1, 0
    acc = flags = 0
    for i, word in enumerate(words):
        if fault in (1, 2) and i == target:
            return i+1, 0, 0, 2, flags
        if fault in (5, 6):
            return 1, 0, 0, 0, 0
        # The integer reference uses one sequential scalar product at a time.
        width = 16 if bf else 8
        mask = (1 << width)-1
        for offset in range(0, 64, width*2):
            x = (word >> offset) & mask
            y = (word >> (offset+width)) & mask
            if bf:
                acc, err = fused(x, y, acc)
                flags |= err
                if err > 1:
                    return i+1, 0, 0, 3, flags
            else:
                acc += signed(x, 8) * signed(y, 8)
    stored = (signed(acc, 32) if bf else acc) & MASK
    if fault == 7:
        return beats, 0, stored, 0, 0
    return beats, 1, stored, 2 if fault in (3, 4) else 0, flags


def cases():
    rows, records = [], []
    def add(name, bf, words, base=0, stall=0, fault=0, target=0):
        n = len(words)
        counts = evaluate(base, n, bf, words, fault, target)
        reads, writes, answer, status, flags = counts
        head = (base, n, int(bf), stall, fault, target, *counts)
        rows.append(" ".join(f"{n:x}" for n in head))
        rows.extend(f"{w:016x}" for w in words+[0]*(31-n))
        records.append(dict(name=name, bf16=bool(bf), beats=n, reads=reads, writes=writes,
                            answer=f"{answer:016x}", status=status, flags=flags, fault=fault))
        return answer, flags

    burst = [0x807f817f017ffe02, 0x0102fefe80808080, 0xff0201ff0080fe81]
    fp = [fp_word(ONE, ONE, 0xbf80, 0x4000), fp_word(0x3f00, ONE, 0x3e80, ONE)]
    if add("negative-fp", 1, fp) != (0xffffffffbe800000, 0):
        raise RuntimeError("negative FP32 anchor")
    if add("signed-bytes", 0, [0x807f807f807f807f]) != ((-65024) & MASK, 0):
        raise RuntimeError("signed int anchor")
    # 2^24, then 1, then -2^24, then 1. The first 1 rounds away.
    order = [fp_word(0x4b80, ONE, ONE, ONE), fp_word(0xcb80, ONE, ONE, ONE)]
    if add("ordered-tie", 1, order, LAST, 1) != (0x3f800000, 1):
        raise RuntimeError("ordered tie anchor")
    add("ordered-tie-ideal", 1, order, LAST)
    add("max-positive", 0, [0x8080808080808080]*31, LAST, 1)
    add("int-ideal", 0, burst)
    add("int-blocked", 0, burst, 256, 2)
    add("misaligned", 1, fp, 8)
    add("empty", 0, [])
    add("out-of-range", 0, burst, LAST+256)
    add("top-address", 1, fp, (1 << 36)-256)
    add("unsupported", 1, [fp_word(ONE, ONE, 0x7f80, ONE)])
    add("tiny", 1, [fp_word(0x0080, 0x3f00, ONE, ONE)])
    add("overflow", 1, order[:1]+[fp_word(0x7f7f, 0x7f7f, ONE, ONE)])
    for fault, name in enumerate(("read-parity", "read-error", "ack-parity", "ack-error",
                                  "reset-wait", "reset-compute", "reset-offer", "reset-done"), 1):
        add(name, fault%2, fp if fault%2 else burst, 0x1a0000200, 1, fault, 1)
        add("recovery-"+name, 0, burst, 256)
    # A repeatable corpus of all legal lengths in both formats.
    state = 0x1288abcd
    def draw():
        nonlocal state
        state = (6364136223846793005*state + 1442695040888963407) & MASK
        return state
    for n in range(1, 32):
        add(f"int-{n}", 0, [draw() for _ in range(n)], 256*n, n%2)
        def number():
            z = draw()
            return (z & 0x807f) | ((111 + (z >> 40)%33) << 7)
        add(f"bf-{n}", 1, [fp_word(*[number() for _ in range(4)]) for _ in range(n)],
            LAST-256*n, (n+1)%2)
    return ("\n".join(rows)+"\n").encode("ascii"), records
