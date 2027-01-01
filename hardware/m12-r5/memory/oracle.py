"""Generate deterministic requests and expected replies using a flat word array."""
import hashlib
import random


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def parity_byte(word):
    value = 0
    for bit in range(32):
        if word & (1 << bit):
            value ^= 1 << (bit // 4)
    return value


def pack(values, width):
    return sum(value << (width * i) for i, value in enumerate(values))


def pattern(addr):
    # Odd multiplier gives a distinct, reproducible payload at each address.
    return (0x90A8BC57 + addr * 0x9E3779B9) & 0xFFFFFFFF


def fairness(ports):
    """Check all eligible sets containing a fixed target, for every scan start."""
    cases = 0
    for start in range(ports):
        for mask in range(1, 1 << ports):
            eligible = [p for p in range(ports) if mask >> p & 1]
            winner = min(eligible, key=lambda p: (p - start) % ports)
            for target in eligible:
                cases += 1
                if winner != target:
                    require((target - winner - 1) % ports < (target - start) % ports,
                            "priority did not advance")
    return dict(cases=cases, max_bypasses=ports-1)


def vectors(ports, xor_bank):
    all_ready = (1 << ports) - 1
    memory = [None] * 4096
    pending = [None] * ports
    blocked = {}
    start = [0] * 8
    trace = bytearray()
    counts = dict(cycles=0, reads=0, writes=0, retired=0, flushed=0, stalled_port_cycles=0,
                  peak_grants=0, eight_grant_cycles=0, detected=0, injections=0,
                  undetected_controls=0, fairness_grants=0)

    def bank(addr):
        return (addr ^ ((addr >> 3) if xor_bank else 0)) & 7

    def address(b, row):
        return (row << 3) | (b ^ (row & 7 if xor_bank else 0))

    # Requests map a port to (address, store data). None denotes a read.
    def tick(requests, ready=all_ready, reset=False, fault=None):
        valid = write = grant = active = writing = 0
        addresses = [0] * ports
        data = [0] * ports
        rows = [0] * 8
        parity = [0] * 8
        candidates = [[] for _ in range(8)]
        if not reset:
            for p, item in blocked.items():
                require(requests.get(p) == item, "unstable request")
        blocked.clear()
        if fault is None:
            where = mask = 0
        else:
            where, mask = fault
            memory[where] ^= mask
            counts["injections"] += 1
        for p, (addr, value) in requests.items():
            valid |= 1 << p
            addresses[p] = addr
            if value is not None:
                write |= 1 << p
                data[p] = value
        if reset:
            start[:] = [0] * 8
        for p, reply in enumerate(pending):
            if reply is not None:
                if reset or ready >> p & 1:
                    counts["flushed" if reset else "retired"] += 1
                    pending[p] = None
                else:
                    counts["stalled_port_cycles"] += 1
            if not reset and pending[p] is None and p in requests:
                candidates[bank(addresses[p])].append(p)

        for b, group in enumerate(candidates):
            if not group:
                continue
            p = min(group, key=lambda i: (i - start[b]) % ports)
            start[b] = (p + 1) % ports
            grant |= 1 << p
            active |= 1 << b
            addr, value = requests[p]
            rows[b] = addr >> 3
            if value is not None:
                counts["writes"] += 1
                writing |= 1 << b
                parity[b] = parity_byte(value)
                memory[addr] = value | (parity[b] << 32)
                pending[p] = 0
            else:
                counts["reads"] += 1
                stored = memory[addr]
                require(stored is not None, "uninitialized reference read")
                word = stored & 0xFFFFFFFF
                error = parity_byte(word) != stored >> 32
                pending[p] = word | (int(error) << 32)
                counts["detected"] += error
        if not reset:
            blocked.update({p: v for p, v in requests.items() if not (grant >> p & 1)})
        response = sum(1 << p for p, r in enumerate(pending) if r is not None)
        payload = pack((r or 0 for r in pending), 33)
        fields = (int(reset), valid, write, pack(addresses, 12), pack(data, 32),
                  ready, grant, response, payload, active, writing, pack(rows, 9),
                  pack(parity, 8), bank(where), where >> 3, mask)
        trace.extend((" ".join(f"{n:x}" for n in fields) + "\n").encode("ascii"))
        counts["cycles"] += 1
        n = bin(grant).count("1")
        counts["peak_grants"] = max(n, counts["peak_grants"])
        counts["eight_grant_cycles"] += n == 8
        return grant

    tick({}, reset=True)
    # Address-unique sweep. Each full nine-port batch uses all eight banks.
    for store in (True, False):
        for row in range(512):
            for offset in range(0, 8, ports):
                group = {}
                for p in range(min(ports, 8-offset)):
                    addr = row * 8 + offset + p
                    group[p] = (addr, pattern(addr) if store else None)
                require(tick(group) == (1 << len(group)) - 1, "sweep throughput")
    tick({})

    # Continuous contention, then an idle gap that must preserve rotation.
    for b in range(8):
        tick({}, reset=True)
        group = {p: (address(b, p), None) for p in range(ports)}
        for i in range(3*ports + 1):
            require(tick(group) == 1 << (i % ports), "fairness")
            counts["fairness_grants"] += 1
        while blocked:
            tick(dict(blocked))
        tick({})
        tick({0: group[0]})
        tick({})
        require(tick(group) == 2, "idle gap")

    # Full bit sweep in every bank. Two data flips sharing a nibble and a
    # matching data/parity pair intentionally evade this code.
    tick({}, reset=True)
    for b in range(8):
        for i, mask in enumerate([1 << n for n in range(40)] + [0x11, 3, (1 << 32) | 1]):
            addr = address(b, (b * 61 + i) % 512)
            tick({0: (addr, None)}, fault=(addr, mask))
            require(pending[0] >> 32 == int(i <= 40), "unexpected fault classification")
            counts["undetected_controls"] += i > 40
            if i == 0:
                for j in range(4):
                    tick({0: (addr, pattern(addr)), 1: (address(b, 500+j), None)},
                         ready=all_ready ^ 1)
            tick({0: (addr, pattern(addr))})
            tick({0: (addr, None)})
            require(pending[0] == pattern(addr), "repair")

    # A reset must flush both held and fresh replies and suppress a write.
    tick({0: (0, 0xBAADF00D)})
    tick({1: (0, None)}, ready=0)
    tick({2: (0, 0)}, ready=0, reset=True)
    tick({0: (0, None)})
    require(pending[0] == 0xBAADF00D, "reset changed stored word")

    # Mixed conflicts, backpressure and resets. Retain every unaccepted offer.
    rng = random.Random(0x2881205)
    for i in range(1200):
        requests = dict(blocked)
        for p in range(ports):
            if p not in requests and rng.getrandbits(3):
                addr = rng.getrandbits(3 if i % 4 == 0 else 12)
                requests[p] = (addr, rng.getrandbits(32) if rng.getrandbits(1) else None)
        tick(requests, rng.getrandbits(ports), reset=(i % 173 == 172))
    while blocked:
        tick(dict(blocked))
    tick({})
    require(counts["reads"] + counts["writes"] == counts["retired"] + counts["flushed"],
            "response accounting")
    require(counts["detected"] == 328 and counts["undetected_controls"] == 16,
            "fault coverage")
    require(counts["peak_grants"] == min(ports, 8), "missing maximum parallelism")
    return bytes(trace), dict(ports=ports, xor_bank=xor_bank,
                              trace_sha256=hashlib.sha256(trace).hexdigest(), **counts)
