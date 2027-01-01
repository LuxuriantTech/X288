"""Exact dyadic integer reference. No host floating arithmetic is used."""
from collections import Counter
import random

SEED = 2881632


def decode(bits, width):
    fraction = bits & ((1<<width)-1)
    exponent = bits >> width & 255
    if exponent == 255 or (not exponent and fraction):
        raise ValueError("outside supported domain")
    if not exponent:
        return 0, 0
    magnitude = (1<<width) + fraction
    return (-magnitude if bits >> (width+8) else magnitude), exponent-127-width


def exact(a,b,c):
    try:
        x, ex = decode(a,7)
        y, ey = decode(b,7)
        z, ez = decode(c,23)
    except ValueError:
        return 0,8
    # The smallest possible product quantum is 2^-266. Represent the complete
    # expression as a single signed integer in these units before rounding.
    total = ((x*y) << (266+ex+ey)) + (z << (266+ez))
    if not total:
        return 0,0
    magnitude = abs(total)
    leading = magnitude.bit_length()-1
    exponent = leading-266
    if exponent < -126:
        return 0,3
    unit = 1 << (leading-23)
    significand, rest = divmod(magnitude,unit)
    if 2*rest > unit or (2*rest == unit and significand%2):
        significand += 1
    if significand == 1<<24:
        significand >>= 1
        exponent += 1
    if exponent > 127:
        return 0,5
    return ((int(total<0)<<31) | ((exponent+127)<<23) | (significand-(1<<23))), int(rest!=0)


def directed():
    # Hand-derived encodings anchor ties, cancellation, tiny products and faults.
    tests = [
        (0x3f80,0x3f80,0x3f800000,0x40000000,0),
        (0x3f80,0x3f80,0xbf800000,0,0),
        (0x8000,0x3f80,0x80000000,0,0),
        (0x3f80,0x3380,0x3f800000,0x3f800000,1),
        (0x3f80,0x3380,0x3f800001,0x3f800002,1),
        (0x3f80,0x3380,0x3fffffff,0x40000000,1),
        (0x3f80,0xb300,0x3f800000,0x3f800000,1),
        (0x3f80,0xbf80,0x3f800001,0x34000000,0),
        (0x3f80,0xbf80,0x3f7fffff,0xb3800000,0),
        (0x0080,0x3f80,0,0x00800000,0),
        (0x0080,0x3f00,0,0,3),
        (0x0080,0x0080,0x00800000,0x00800000,1),
        (0x8080,0x0080,0x00800000,0,3),
        (0x7f7f,0x7f7f,0,0,5),
        (0x7f7f,0x4000,0xff7f0000,0x7f7f0000,0),
        (0x7f00,0x3380,0x7f7fffff,0,5),
        (0,0x3f80,0x7f7fffff,0x7f7fffff,0),
        (0x7f80,0,0,0,8),
        (0xffc1,0x3f80,0,0,8),
        (0x0001,0x3f80,0,0,8),
        (0x3f80,0x807f,0,0,8),
        (0x3f80,0x3f80,1,0,8),
        (0x3f80,0x3f80,0xff800000,0,8),
    ]
    for a,b,c,r,f in tests:
        assert exact(a,b,c) == (r,f), (hex(a),hex(b),hex(c),exact(a,b,c))
        yield a,b,c


def operands():
    for abc in directed():
        yield "directed",abc
    rng = random.Random(SEED)
    for _ in range(16000):
        yield "raw",(rng.getrandbits(16),rng.getrandbits(16),rng.getrandbits(32))
    # Every pair of normalized BF16 fractions at unit exponent, with a
    # near-opposite FP32 addend to exercise exact and near cancellation.
    for i in range(128):
        for j in range(128):
            a,b = 0x3f80+i,0x3f80+j
            product,flag = exact(a,b,0)
            assert flag == 0
            c = (product + rng.choice((-2,-1,0,1,2))) | 0x80000000
            yield "cancellation",(a,b,c)
    # Opposite signs, ties and sticky right shifts around the rounding boundary.
    for gap in (0,1,2,3,4,8,15,16,22,23,24,25,26,27,28,31,63,125):
        for _ in range(512):
            a = (rng.randrange(2)<<15) | ((127-gap)<<7) | rng.randrange(128)
            b = 0x3f80 | rng.randrange(128)
            c = (rng.randrange(2)<<31) | (127<<23) | rng.getrandbits(23)
            yield "alignment",(a,b,c)
    for ea in (1,2,126,127,128,253,254):
        for eb in (1,2,126,127,128,253,254):
            for ec in (1,2,126,127,128,253,254):
                for _ in range(12):
                    yield "boundaries",((ea<<7)|rng.getrandbits(7),
                        (rng.randrange(2)<<15)|(eb<<7)|rng.getrandbits(7),
                        (rng.randrange(2)<<31)|(ec<<23)|rng.getrandbits(23))


def vectors():
    pipe = [None]*3
    lines, groups, counts = [], Counter(), Counter()
    cancelled = 0

    def cycle(reset=0, item=None):
        nonlocal cancelled
        a,b,c = item or (0,0,0)
        if reset:
            cancelled += sum(v is not None for v in pipe)
            pipe[:] = [None]*3
            wanted = None
        else:
            pipe.append(exact(a,b,c) if item else None)
            wanted = pipe.pop(0)
        r,f = wanted or (0,0)
        if wanted:
            counts[str(f)] += 1
        lines.append(f"{reset} {int(item is not None)} {a:x} {b:x} {c:x} {int(wanted is not None)} {r:x} {f:x}")
    cycle(reset=1)
    for i,(category,abc) in enumerate(operands()):
        if i == 1024:
            cycle(reset=1)
        if i % 127 == 126:
            cycle()
        groups[category] += 1
        cycle(item=abc)
    for _ in range(3):
        cycle()
    assert sum(counts.values()) + cancelled == sum(groups.values())
    return ("\n".join(lines)+"\n").encode("ascii"), dict(
        seed=SEED, cycles=len(lines), inputs=dict(groups), checked=sum(counts.values()),
        reset_cancelled=cancelled, flag_histogram=dict(counts))
