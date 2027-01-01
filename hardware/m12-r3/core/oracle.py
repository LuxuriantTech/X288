"""Independent transaction model and deterministic interface traces."""
from collections import Counter, deque
from fractions import Fraction

LOAD, BF16, DOT2, READ = range(4)
NAMES = ("load", "bf16", "dot2", "read")
ONE = 0x3f80
MASK = 0xffffffff


def scale(e):
    return Fraction(1 << e) if e >= 0 else Fraction(1, 1 << -e)


def unpack(bits, width):
    sign = -1 if bits >> (width + 8) else 1
    e = bits >> width & 255
    mantissa = bits % (1 << width)
    if e == 255 or (not e and mantissa):
        raise ValueError("unsupported")
    return sign * ((1 << width) + mantissa) * scale(e-127-width) if e else Fraction(0)


def fused(a, b, c):
    """Use exact rationals with Python's nearest-even round on Fraction."""
    try:
        value = unpack(a, 7) * unpack(b, 7) + unpack(c, 23)
    except ValueError:
        return 0, 8
    if not value:
        return 0, 0
    z = abs(value)
    if z < scale(-126):
        return 0, 3
    e = z.numerator.bit_length() - z.denominator.bit_length()
    if scale(e) > z:
        e -= 1
    scaled = z / scale(e-23)
    sig = round(scaled)
    # Adding the implicit bit to the biased exponent also handles carry.
    encoded = ((e+126) << 23) + sig
    if encoded >= 0x7f800000:
        return 0, 5
    return ((value < 0) << 31) | encoded, int(scaled != sig)


def byte(x):
    return ((x & 255) ^ 128) - 128


def execute(op, a, b, c, bad):
    if bad:
        return 0, 16
    if op == LOAD:
        return (a << 16) | b, 0
    if op == BF16:
        return fused(a, b, c)
    if op == DOT2:
        return (c + byte(a)*byte(b) + byte(a>>8)*byte(b>>8)) & MASK, 0
    return c, 0


def command(op, slot, a=0, b=0, flip=0):
    body = (op << 34) | (slot << 32) | (a << 16) | b
    return ((body << 1) | (body.bit_count() & 1)) ^ flip


class Model:
    def __init__(self):
        self.trace = []
        self.pending = deque()
        self.stats = Counter()
        self.run = self.block = 0
        self.acc = [0]*4
        self.last = [-10]*4
        self.waiting = None

    def tick(self, request=None, sink=True, reset=False):
        cycle = len(self.trace)
        s = self.stats
        valid = request is not None
        bits = request or 0
        op, slot = bits >> 35, bits >> 33 & 3
        a, b = bits >> 17 & 65535, bits >> 1 & 65535
        if reset:
            s["resets"] += 1
            s["flushed"] += len(self.pending)
            self.pending.clear()
            self.last = [-10]*4
            self.acc = [0]*4
        elif self.waiting is not None and request != self.waiting:
            raise RuntimeError("sender changed a blocked command")
        distance = cycle - self.last[slot]
        ready = not reset and distance >= 4 and len(self.pending) < 6
        take = valid and ready
        self.waiting = request if valid and not reset and not ready else None
        out = bool(self.pending and self.pending[0][0] <= cycle)
        payload = self.pending[0][1] if out else 0
        stimulus = (reset << 39) | (valid << 38) | (bits << 1) | sink
        reference = (ready << 42) | (out << 41) | payload
        self.trace.append(f"{stimulus:010x} {reference:011x}\n")
        if valid and not ready and not reset:
            s["hazard_cycles" if distance < 4 else "credit_cycles"] += 1
        self.run = self.run+1 if take else 0
        self.block = self.block+1 if out and not sink else 0
        s["max_issue_run"] = max(s["max_issue_run"], self.run)
        s["max_held_run"] = max(s["max_held_run"], self.block)
        if out and sink:
            self.pending.popleft()
            s["retired"] += 1
            s["retired_"+NAMES[payload >> 39]] += 1
            s[f"flags_{payload & 31:02x}"] += 1
        if out and not sink:
            s["held"] += 1
        if take:
            s["accepted"] += 1
            s["distance_four"] += int(distance == 4)
            self.last[slot] = cycle
            data, flags = execute(op, a, b, self.acc[slot], bits.bit_count() & 1)
            # Serial architectural state is valid because of the issue rule.
            if flags in (0, 1) and op != READ:
                self.acc[slot] = data
            response = (op << 39) | (slot << 37) | (data << 5) | flags
            self.pending.append((cycle+5, response))
            s["max_outstanding"] = max(s["max_outstanding"], len(self.pending))
        return take

    def issue(self, *args):
        req = command(*args)
        for _ in range(12):
            if self.tick(req):
                return
        raise RuntimeError("unexpected loss of progress")

    def drain(self):
        for _ in range(12):
            if not self.pending:
                return
            self.tick()
        raise RuntimeError("unexpected drain failure")


def vectors():
    m = Model()
    m.tick(reset=True)
    for slot in range(4):
        m.issue(READ, slot)
    anchors = [
        # op, prior, a, b, expected result, expected flags
        (BF16, 0, ONE, ONE, 0x3f800000, 0),
        (BF16, 0xbf800000, ONE, ONE, 0, 0),
        (BF16, 0x3f800000, ONE, 0x3380, 0x3f800000, 1),
        (BF16, 0x3f800001, ONE, 0x3380, 0x3f800002, 1),
        (BF16, 0x3fffffff, ONE, 0x3380, 0x40000000, 1),
        (BF16, 0x80000000, 0x8000, ONE, 0, 0),
        (BF16, 0x00800000, 0x8080, 0x0080, 0, 3),
        (BF16, 0xff7f0000, 0x7f7f, 0x4000, 0x7f7f0000, 0),
        (BF16, 0x40000000, 0x7f7f, 0x7f7f, 0, 5),
        (BF16, 0x40000000, 0xffc1, ONE, 0, 8),
        (BF16, 1, ONE, ONE, 0, 8),
        (DOT2, 0xffffffff, 0x8080, 0x8080, 32767, 0),
        (DOT2, 0, 0x8080, 0x7f7f, 0xffff8100, 0),
        (DOT2, 0x7fffffff, 0xff02, 0x0101, 0x80000000, 0),
    ]
    for op, c, a, b, data, flags in anchors:
        if execute(op, a, b, c, False) != (data, flags):
            raise RuntimeError("oracle anchor failed")
        m.issue(LOAD, 0, c >> 16, c & 65535)
        m.issue(op, 0, a, b)
        m.issue(READ, 0)
    for bit in range(37):
        m.issue(BF16, 0, ONE, ONE, 1 << bit)
        m.issue(READ, 0)
    for i in range(256):
        m.issue(DOT2, i % 4, i*257, 0x817f)
    m.drain()
    for i in range(6):
        if not m.tick(command(LOAD, i%4, 0x1234, i), sink=False):
            raise RuntimeError("burst blocked early")
    blocked = command(READ, 3)
    for _ in range(1024):
        if m.tick(blocked, sink=False):
            raise RuntimeError("overflowed response budget")
    m.issue(READ, 3)
    m.drain()
    for n in range(1, 7):
        for i in range(n):
            m.tick(command(LOAD, i%4, 0xdead, i), sink=False)
        if n == 6:
            for _ in range(12):
                m.tick(sink=False)
        m.tick(command(LOAD, 0, 1, 2), reset=True)
        for i in range(4):
            m.issue(READ, i)
        m.drain()
    # Deterministic raw patterns, frequent dependencies and uneven sink service.
    state = 0x28812003

    def draw():
        nonlocal state
        state ^= (state << 13) & MASK
        state ^= state >> 17
        state ^= (state << 5) & MASK
        return state

    req = None
    for i in range(16000):
        if req is None and draw()%10:
            op = (LOAD, BF16, BF16, DOT2, READ)[draw()%5]
            slot = draw()%4
            a, b = draw()%65536, draw()%65536
            flip = 1 << (draw()%37) if draw()%47 == 0 else 0
            req = command(op, slot, a, b, flip)
        reset = i % 997 == 996
        if m.tick(req, sink=draw()%10 < 7, reset=reset) or reset:
            req = None
    while req is not None and not m.tick(req):
        pass
    for slot in range(4):
        m.issue(READ, slot)
    m.drain()
    m.tick()
    m.stats.update(cycles=len(m.trace), anchors=len(anchors), parity_bit_positions=37)
    return "".join(m.trace).encode("ascii"), dict(m.stats)
