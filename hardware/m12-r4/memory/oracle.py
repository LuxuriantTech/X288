"""Generate cycle vectors from a flat logical memory and four rotating queues."""
from collections import Counter

PORTS = range(5)
BANKS = range(4)
SEED = 0x2881204
RANDOM_CYCLES = 8192


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def pack(values, width=1):
    return sum(int(x) << (i * width) for i, x in enumerate(values))


class Model:
    def __init__(self, xor):
        self.xor = xor
        self.words = {}
        self.requests = {}
        self.replies = {}
        self.priority = [0]*4
        self.wait = [0]*5
        self.trace = []
        self.count = Counter()
        self.per_port = [0]*5
        self.wait_hist = [0]*5

    def bank(self, addr):
        return (addr ^ ((addr >> 2) if self.xor else 0)) % 4

    def step(self, offers=None, ready=31, reset=False, fault=None):
        # A request is (logical address, optional store value). Unaccepted
        # requests remain on the pins. Each reply is (data, error).
        for p, request in (offers or {}).items():
            require(p not in self.requests, "producer changed a pending request")
            self.requests[p] = request
        inject = 0
        if fault:
            addr, flip = fault
            self.words[addr] ^= flip
            inject = (self.bank(addr) << 43) | ((addr >> 2) << 33) | flip
            self.count["fault_injections"] += 1
        req = self.requests
        resp = {} if reset else self.replies
        pops = {p for p in resp if (ready >> p) & 1}
        wins = set()
        c = self.count
        if not reset:
            eligible = {p for p in req if p not in resp or p in pops}
            for b in BANKS:
                contenders = [p for p in eligible if self.bank(req[p][0]) == b]
                if contenders:
                    c["contended_bank_cycles"] += len(contenders) > 1
                    p = min(contenders, key=lambda x: (x-self.priority[b]) % 5)
                    self.priority[b] = (p+1) % 5
                    wins.add(p)
            for p in eligible:
                if p in wins:
                    self.wait_hist[self.wait[p]] += 1
                    self.wait[p] = 0
                else:
                    self.wait[p] += 1
                    require(self.wait[p] <= 4, "eligible request starved")

        valid = pack(p in req for p in PORTS)
        writes = pack(p in req and req[p][1] is not None for p in PORTS)
        addresses = pack((req.get(p, (0, None))[0] for p in PORTS), 12)
        data = pack((req.get(p, (0, None))[1] or 0 for p in PORTS), 32)
        stim = (int(reset)<<235) | (valid<<230) | (writes<<225) | (addresses<<165) | (data<<5) | ready
        result = (pack(p in wins for p in PORTS)<<170) | (pack(p in resp for p in PORTS)<<165)
        for p, (value, error) in resp.items():
            result |= (error<<(160+p)) | (value<<(32*p))
        self.trace.append(f"{stim:059x} {inject:012x} {result:044x}\n")
        if reset:
            c["resets"] += 1
            c["flushed"] += len(self.replies)
            self.requests.clear()
            self.replies.clear()
            self.priority = [0]*4
            self.wait = [0]*5
            return wins

        c["accepted"] += len(wins)
        c["retired"] += len(pops)
        c["four_accept_cycles"] += len(wins) == 4
        c["same_edge_replacements"] += len(wins & pops)
        c["stalled_reply_port_cycles"] += len(resp) - len(pops)
        for p in pops:
            c["error_replies"] += self.replies.pop(p)[1]
        for p in wins:
            self.per_port[p] += 1
            addr, value = self.requests.pop(p)
            if value is None:
                word = self.words[addr]
                self.replies[p] = word & 0xffffffff, word.bit_count() & 1
                c["reads"] += 1
            else:
                self.words[addr] = value | ((value.bit_count() & 1) << 32)
                self.replies[p] = 0, 0
                c["writes"] += 1
        return wins

    def drain(self):
        for _ in range(6):
            if not self.requests and not self.replies:
                return
            self.step()
        require(not self.requests and not self.replies, "failed to drain")


def vectors(xor):
    m = Model(xor)
    m.step(reset=True)
    # Reset discards a pending acknowledgement and a concurrent request,
    # while the previous edge's write remains visible.
    m.step({4: (0, 0x87654321)})
    m.step({0: (0, 12)}, ready=0, reset=True)
    m.step({4: (0, None)})
    m.step({4: (0, 123), 1: (0, 42)}, ready=15)
    for _ in range(256):
        require(m.step({1: (0, None)}, ready=15) == {1}, "blocked client locked bank")
    m.drain()
    m.step({0: (0, None), 1: (4, 42)})
    m.drain()
    # Alternating writers and readers to the same address must serialize
    # in round-robin order. Check exact service counts on every bank.
    for b in BANKS:
        m.step(reset=True)
        before = m.per_port.copy()
        for i in range(200):
            m.step({p: (b, (i<<8)+p if p % 2 == 0 else None)
                    for p in PORTS if p not in m.requests})
        require([m.per_port[p]-before[p] for p in PORTS] == [40]*5, "unequal service")
        m.drain()

    def sweep(write):
        for row in range(1024):
            offers = {}
            for col in BANKS:
                addr = 4*row + col
                value = (0x9e3779b9 * (addr+1)) & 0xffffffff if write else None
                offers[(row+col) % 5] = (addr, value)
            require(len(m.step(offers)) == 4, "sweep failed to saturate all banks")
        m.drain()

    sweep(True)
    sweep(False)
    # Flip a parity bit, a data bit and a pair of data bits in every bank.
    # Check the held response while another port repairs the stored word.
    for addr in range(4092, 4096):
        for flip in (1<<32, 1<<31, 3):
            original = m.words[addr] & 0xffffffff
            m.step({0: (addr, None)}, fault=(addr, flip))
            m.step({4: (addr, original)}, ready=30)
            m.step({4: (addr, None)}, ready=30)
            m.drain()

    state = SEED

    def draw(n):
        nonlocal state
        state = (1664525*state + 1013904223) & 0xffffffff
        return (state*n) >> 32

    for i in range(RANDOM_CYCLES):
        offers = {}
        for p in PORTS:
            if p not in m.requests and draw(10) < 8:
                addr = draw(16 if draw(2) else 4096)
                offers[p] = (addr, draw(1<<32) if draw(5) < 2 else None)
        m.step(offers, ready=draw(32) | draw(32), reset=i % 503 == 502)
    m.drain()
    sweep(False)
    m.step()
    c = m.count
    require(c["accepted"] == c["retired"]+c["flushed"] == sum(m.wait_hist), "lost transfer")
    require(c["error_replies"] == 8 and all(m.wait_hist), "fault or arbitration coverage lost")
    return "".join(m.trace).encode("ascii"), dict(c, cycles=len(m.trace), per_port=m.per_port,
                                                  eligible_wait_cycles=m.wait_hist)
