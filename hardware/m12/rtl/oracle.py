"""Reference mapping, transaction-level scoreboard and execution workload."""
import random
from collections import Counter

CAP = 576_000_000_000
BANK = CAP // 12
PAGE = 2 ** 21
GROUPS, TAIL = divmod(BANK * 3, PAGE)
START = GROUPS * PAGE * 4
MASK = (1 << 64) - 1
PORTS = range(4)
BANKS = range(12)


def route(a):
    assert 0 <= a < CAP
    group, position = divmod(a, 4 * PAGE)
    q, inner = divmod(position, PAGE if group < GROUPS else TAIL)
    stripe, low = divmod(group * PAGE + inner, 256)
    row, slot = divmod(stripe, 3)
    return 3 * q + slot, 256 * row + low


def inverse(k, offset):
    q, slot = divmod(k, 3)
    row, byte = divmod(offset, 256)
    group, inner = divmod((row * 3 + slot) * 256 + byte, PAGE)
    return group * 4 * PAGE + q * (PAGE if group < GROUPS else TAIL) + inner


def pack(values, bits=1):
    return sum(int(x) << (bits * i) for i, x in enumerate(values))


def emit(f, *nums):
    f.write(" ".join(f"{n:x}" for n in nums) + "\n")


def mappings(work, seed):
    rng = random.Random(seed)
    edges = [0, CAP, 2**41 - 1] + [2**n for n in range(41)]
    edges += [g * 4 * PAGE + q * PAGE for q in PORTS for g in (0, 1, GROUPS-1)]
    edges += [START + q * TAIL for q in PORTS]
    probes = {x + d for x in edges for d in (-257,-256,-1,0,1,7,8,255,256)
              if 0 <= x + d < 2**41}
    probes.update(inverse(k, off) for k in BANKS for off in (0, 255, 256, BANK-8, BANK-1))
    # Every shortened stripe, first and last byte.
    probes.update(x+d for x in range(START, CAP, 256) for d in (0,255))
    probes.update(rng.randrange(CAP) for _ in range(6000))
    probes.update(rng.randrange(2**41) for _ in range(2000))
    with (work / "map.txt").open("w", newline="") as f:
        for a in sorted(probes):
            if a >= CAP:
                emit(f, a, 0, 0, 0)
                continue
            k, o = route(a)
            assert k < 12 and o < BANK and inverse(k, o) == a
            emit(f, a, 1, k, o)
    return len(probes)


def trace(work, seed):
    rng = random.Random(seed + 1)
    counts, hits, fairness = Counter(), Counter(), []
    mem = {}
    # Requests are retained until accepted, even when the previous reply stalls.
    req = [None] * 4
    busy = set()
    faults = set()
    pending, held = {}, {}
    head = [0] * 12
    total = 6150
    with (work / "trace.txt").open("w", newline="") as f:
        for t in range(total):
            reset = t in (0, 49, 335, 728, 1893, 5051)
            hot = 0 < t < 49
            if reset:
                counts["cancelled"] += len(busy)
                counts["locks_cancelled"] += len(held)
                req = [None] * 4
                busy.clear()
                faults.clear()
                pending.clear()
                held.clear()
                head = [0] * 12
            for i in PORTS:
                if req[i] is not None or t >= 6100:
                    continue
                if hot or t == 0:
                    a = 0
                elif 50 <= t <= 180:
                    a = inverse(i*3, 8 * (t % 8))
                elif rng.random() < 0.18:
                    continue
                else:
                    a = rng.choice([rng.randrange(CAP//8)*8, inverse(rng.randrange(12),BANK-8),
                                    rng.randrange(16)*8, rng.randrange(128)*8, 0,
                                    START+rng.randrange((CAP-START)//8)*8])
                    if rng.random() < 0.09:
                        a = rng.choice((a+1, CAP, 2**41-8, CAP-4))
                req[i] = (a, rng.getrandbits(1), rng.getrandbits(64))

            unblocked = hot or t >= 6100 or 50 <= t <= 180
            ready = [unblocked or rng.random() < .67 for _ in PORTS]
            br = [unblocked or rng.random() < .65 for _ in BANKS]
            if 90 <= t < 150:
                ready[0] = False
            if 325 <= t < 335:
                br = [False] * 12
            v = [x is not None for x in req]
            addr, wr, data = zip(*(x or (0,0,0) for x in req))
            rv, err, rd, rr = [[0]*12 for _ in range(4)]
            valid, we, off, wd = [[0]*12 for _ in range(4)]
            acc, rsp, bad, payload = [[0]*4 for _ in range(4)]
            releases, issues = [], []
            for i in faults:
                rsp[i] = bad[i] = 1
            for k, (i, due, e, d) in pending.items():
                rr[k] = ready[i]
                if due <= t:
                    rv[k] = rsp[i] = 1
                    err[k] = bad[i] = e
                    rd[k] = payload[i] = d
                    if ready[i]:
                        releases.append(k)
                    else:
                        counts["stalled_bank_replies"] += 1
            contenders = [[] for _ in BANKS]
            for i in PORTS:
                if reset or i in busy or not v[i]:
                    continue
                if addr[i] % 8 or addr[i] >= CAP:
                    acc[i] = 1
                    faults.add(i)
                    counts["local_errors"] += 1
                else:
                    contenders[route(addr[i])[0]].append(i)
            for k, ports in enumerate(contenders):
                if not ports or k in pending:
                    continue
                if len(ports) > 1:
                    counts["contended_bank_cycles"] += 1
                i = held.get(k, min(ports, key=lambda x: (x-head[k]) % 4))
                assert i in ports
                valid[k], we[k], off[k], wd[k] = 1, wr[i], route(addr[i])[1], data[i]
                if not br[k]:
                    held[k] = i
                    counts["stalled_bank_requests"] += 1
                    continue
                held.pop(k, None)
                acc[i] = 1
                issues.append((k, i))
                if hot or t == 0:
                    fairness.append(i)
            emit(f, reset, pack(v), pack(wr), pack(addr,41), pack(data,64), pack(ready), pack(br),
                 pack(rv), pack(err), pack(rd,64), pack(acc), pack(rsp), pack(bad),
                 pack(payload,64), pack(valid), pack(we), pack(off,36), pack(wd,64), pack(rr))
            for k in releases:
                del pending[k]
            for i in PORTS:
                if rsp[i] and ready[i]:
                    busy.remove(i)
                    faults.discard(i)
                    counts["responses"] += 1
                if acc[i]:
                    req[i] = None
                    busy.add(i)
                    counts["accepted"] += 1
            counts["four_way_issues"] += len(issues) == 4
            if 90 <= t < 150:
                counts["issues_during_port0_stall"] += len(issues)
            for k, i in issues:
                head[k] = (i+1) % 4
                hits[k] += 1
                fault = not unblocked and rng.random() < .07
                if fault:
                    counts["bank_write_faults" if wr[i] else "bank_read_faults"] += 1
                if wr[i] and not fault:
                    mem[addr[i]] = data[i]
                value = 0 if fault or wr[i] else mem.get(addr[i], addr[i] ^ 0x12345678)
                pending[k] = (i, t + (1 if unblocked else rng.randint(1,6)), fault, value)
            assert len(busy) == len(pending) + len(faults)
    assert not busy and not held and not any(req)
    assert fairness == list(PORTS)*6 and len(hits) == 12
    assert counts["accepted"] == counts["responses"] + counts["cancelled"]
    assert all(counts[k] > 0 for k in ("four_way_issues", "bank_write_faults", "bank_read_faults",
                                        "cancelled", "locks_cancelled", "issues_during_port0_stall"))
    return dict(cycles=total, bank_accepts=[hits[k] for k in BANKS],
                same_bank_rounds=len(fairness)//4, **counts)


ROWS = 32
COLS = 512


def workload(work, seed):
    rng = random.Random(seed + 2)
    x = [rng.randint(-128,127) for _ in range(COLS)]
    x[:8] = [-128] * 8
    matrix = [[rng.randint(-128,127) for _ in range(COLS)] for _ in range(ROWS)]
    matrix[0] = x[:]
    matrix[1] = [-128] * COLS
    matrix[2] = [127] * COLS
    matrix[3] = [0] * COLS
    expected = [sum(w * v for w,v in zip(row,x)) for row in matrix]
    assert min(expected) < 0 < max(expected)
    memory = {}

    def init(a, vector):
        for j in range(0,len(vector),8):
            k, o = route(a + j)
            assert o < 8192 and (k,o) not in memory
            memory[k,o] = pack([v & 255 for v in vector[j:j+8]],8)

    for q in PORTS:
        init(q*PAGE+4096, x)
    with (work / "cmd.txt").open("w", newline="") as out:
        for i,row in enumerate(matrix):
            group, q = divmod(i, 4)
            base = q * PAGE
            a = base + group * COLS
            b = base + 4096
            d = base + 8192 + group * 8
            init(a, row)
            init(d, [0x55]*8)
            emit(out, a, b, d, COLS//8, *route(d), expected[i] & MASK)
    with (work / "ram.txt").open("w", newline="") as out:
        for key, word in sorted(memory.items()):
            emit(out, *key, word)
    return dict(rows=ROWS, columns=COLS, signed_int8_macs=ROWS*COLS,
                reads=ROWS*COLS//4, writes=ROWS, cpu_results=expected)
