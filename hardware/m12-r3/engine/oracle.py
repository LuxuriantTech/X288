"""Integer model for all 64 compute engines. No HDL or tool imports."""

from random import Random
from hashlib import sha256

CAP = 144_000_000_000
FRAME = 64 * 256
MASK = (1 << 64) - 1
SEED = 2886403
CASES = (
    ("reset", 0, 0, 4),
    ("ideal", 1, 0, 8),
    ("stall", 2, 0, 8),
    ("rotation_1", 2, 256, 1),
    ("rotation_2", 2, 512, 13),
    ("last_frame", 2, CAP-FRAME, 31),
    ("faults", 3, CAP-FRAME, 7),
    ("unaligned", 4, 8, 8),
    ("zero", 4, 0, 0),
    ("tail_overrun", 4, CAP-FRAME+256, 1),
    ("outside", 4, CAP, 8),
    ("wrap", 4, 2**38-256, 31),
    ("reset_divide", 5, CAP-FRAME, 1),
    ("reset_buffered", 6, 512, 3),
    ("reset_reply", 7, 256, 2),
    ("all_read_errors", 8, (2**18-1)*256, 3),
    ("ack_corruption", 9, (2**24-1)*256, 2),
    ("eager", 10, (2**29+1)*256, 5),
    ("reset_completion", 11, 0, 1),
    ("after_reset", 2, (2**12+1)*256, 4),
)


def generate():
    lines, cases = [], {}
    for idx, (name, kind, base, beats) in enumerate(CASES):
        rng = Random(SEED if name in ("ideal","stall") else SEED + idx)
        valid = not (base % 256 or base + FRAME > CAP or not beats)
        if valid != (kind != 4):
            raise ValueError(f"Incorrect test class for {name}")
        mask = (1 << 5 | 1 << 31 | 1 << 63) if kind == 3 else 0
        if kind == 8:
            mask = MASK
        if kind == 9:
            mask = (1 << 0) | (1 << 32) | (1 << 63)
        status = 1 if not valid else 2 if mask else 0
        lines.append(f"{idx:x} {kind:x} {base:x} {beats:x} {status:x} {mask:x}")
        sums = []
        if valid:
            for core in range(64):
                x = [rng.randint(-128,127) for _ in range(beats*4)]
                y = [rng.randint(-128,127) for _ in x]
                if core in (0,1):
                    x = [-128] * len(x)
                    y = [-128 if core==0 else 127] * len(y)
                result = sum(a*b for a,b in zip(x,y))
                sums.append(result)
                lines.append(f"{result & MASK:016x}")
                pairs = bytes(z & 255 for pair in zip(x,y) for z in pair)
                for pos in range(0,len(pairs),8):
                    lines.append(pairs[pos:pos+8][::-1].hex())
        cases[name] = dict(base=base, beats=beats, status=status, failed_mask=f"{mask:016x}",
                           cpu_sha256=sha256(str(sums).encode("ascii")).hexdigest())
    return ("\n".join(lines)+"\n").encode("ascii"), cases
