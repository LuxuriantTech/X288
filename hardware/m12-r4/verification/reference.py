"""Independent integer oracle and deterministic cluster stimuli. No RTL imports."""
from collections import Counter
from dataclasses import dataclass, replace

ONE, NEG, HALF = 0x3f800000, 0xbf800000, 0x3f000000
MASK = (1 << 32) - 1
SEED = 0x58120417


class NumericError(Exception):
    pass


def units(word):
    """Signed integer in units of 2**-149. Reject unsupported inputs."""
    exp = word >> 23 & 255
    mantissa = word & 0x7fffff
    if exp == 255 or (not exp and mantissa):
        raise NumericError
    if not exp:
        return 0
    return (-1 if word >> 31 else 1) * ((0x800000 + mantissa) << (exp - 1))


def operand(raw):
    units(raw)
    high, tail = divmod(raw, 65536)
    return units((high + (tail > 32768 or (tail == 32768 and high % 2))) << 16)


def fused(a, b, c):
    """Exact dyadic product plus addend, all in units of 2**-298."""
    exact = a * b + (units(c) << 149)
    if not exact:
        return 0
    magnitude = abs(exact)
    unbiased = magnitude.bit_length() - 1 - 298
    if unbiased < -126:  # R3 flags tininess before rounding
        raise NumericError
    scale = 1 << (unbiased + 298 - 23)
    q, remainder = divmod(magnitude, scale)
    q += (2 * remainder > scale or (2 * remainder == scale and q % 2))
    if q == (1 << 24):
        q >>= 1
        unbiased += 1
    if unbiased > 127:
        raise NumericError
    return ((exact < 0) << 31) | ((unbiased + 127) << 23) | (q - 0x800000)


def dot(a, b):
    def pair(x):
        return [v - 256 if v >= 128 else v for v in (x & 255, (x >> 8) & 255)]
    return sum(i * j for i, j in zip(pair(a), pair(b)))


@dataclass(frozen=True)
class Job:
    a: int
    b: int
    d: int
    g: int
    n: int = 1
    sa: int = 1
    sb: int = 1
    flags: int = 0

    def packed(self):
        return (self.a | self.b << 12 | self.d << 24 | self.g << 36 |
                self.n << 48 | self.sa << 56 | self.sb << 64 | self.flags << 72)

    def evaluate(self, image, corrupt):
        """Return completion code and final D, including an untouched seed on faults."""
        f = self.flags
        old = image[self.d]

        def read(addr):
            if addr in corrupt:
                raise IOError
            return image[addr]

        if (not self.n or f >= 32 or (f & 1 and f not in (1, 3)) or
                max(self.a + (self.n - 1) * self.sa, self.b + (self.n - 1) * self.sb) >= 4096):
            return 1, old
        try:
            acc = read(self.d) if f & 2 else 0
            for i in range(self.n):
                a, b = read(self.a + i * self.sa), read(self.b + i * self.sb)
                if f & 1:
                    acc = (acc + dot(a, b)) & MASK
                else:
                    acc = fused((-1 if f & 4 else 1) * operand(a), operand(b), acc)
            if f & 8 and units(acc) <= 0:
                acc = 0
            if f & 16 and units(read(self.g)) <= 0:
                acc = 0
            return 0, acc
        except NumericError:
            return 2, old
        except IOError:
            return 3, old


def cases():
    state = SEED

    def rand(n):
        nonlocal state
        state ^= (state << 13) & MASK
        state ^= state >> 17
        state ^= (state << 5) & MASK
        return state % n

    def normal():
        exp = 127 + rand(113) - 56
        return rand(2) << 31 | exp << 23 | rand(1 << 23)

    def layout(i, **kwargs):
        start = i * 128
        return Job(start, start + 64, start + 112, start + 96, **kwargs)

    # Exact half-ULPs in both BF16 operands and in FP32 accumulation.
    # The two triples also distinguish sequential FP32 from exact reduction.
    directed = [
        ([0x3f808000], [ONE], 0, 0, 0),
        ([0x3f818000], [ONE], 0, 0, 0),
        ([ONE], [0xbf808000], 0, 0, 0),
        ([ONE], [0xbf818000], 0, 0, 0),
        ([0x33800000], [ONE], ONE, 2, 0),
        ([0x33800000], [ONE], ONE + 1, 2, 0),
        ([0x4b800000, ONE, 0xcb800000], [ONE] * 3, 0, 0, 0),
        ([0x4b800000, 0xcb800000, ONE], [ONE] * 3, 0, 0, 0),
        ([0xabcd8080], [0x12348080], 0xfffffff0, 3, 0),
        ([0x7f80], [0x807f], 0, 1, 0),
        ([0x7f7f0000], [0x00800000], 0, 0, 0),
        ([0x80000000], [NEG], 0x80000000, 10, 0),
        ([NEG], [ONE], 0, 28, 0x00800000),
        ([ONE], [ONE], 0, 16, 0x80000000),
        ([ONE], [NEG], 0, 8, 0),
        ([0x3f807fff, 0x3f808001], [NEG, ONE], 0, 0, 0),
    ]
    image, jobs = {}, []
    for i, (aa, bb, seed, f, gate) in enumerate(directed):
        job = layout(i, n=len(aa), flags=f)
        image.update({job.d: seed, job.g: gate})
        for k, (a, b) in enumerate(zip(aa, bb)):
            image[job.a + k], image[job.b + k] = a, b
        jobs.append(job)
    yield 'rounding', 0, image, set(), jobs
    # Stores commit before the injected write-reply fault.
    yield 'write_reply', 4, image, set(), jobs

    # Early reset, reset after a write but before its acknowledgement, and
    # reset with all 16 replies blocked. Follow each with fresh commands.
    for wave in range(13):
        reset = {1: 1, 5: 2, 9: 3}.get(wave, 0)
        image, jobs = {}, []
        for i in range(16 if reset else 32):
            start = i * 128
            f = (1 + 2 * rand(2)) if (i + wave) % 3 == 0 else rand(16) * 2
            n = 15 if reset == 1 else rand(15) + 1
            job = Job(start + rand(4), start + 60 + rand(4), start + 124 + rand(4),
                      start + 120 + rand(4), n, rand(5), rand(5), f)
            for k in range(n):
                for addr in [job.a + k * job.sa, job.b + k * job.sb]:
                    image[addr] = rand(1 << 32) if f & 1 else normal()
            image[job.d] = rand(1 << 32) if f & 1 else normal()
            image[job.g] = [NEG, ONE, 0, 0x80000000, normal()][rand(5)]
            jobs.append(job)
        yield 'flush' if reset else 'mixed', reset, image, set(), jobs

    # Full term count and stride limits. The shared input ranges are read only.
    image, jobs = {0: ONE, 4095: NEG, 4094: ONE}, []
    for i in range(16):
        job = Job(0, 4095, 2800 + i, 4094, 255, 0, 0, [0, 1, 3, 30][i % 4])
        if i == 0:
            job = replace(job, a=15, b=14, n=17, sa=255, sb=255)
        if i == 1:
            job = replace(job, a=0, b=1, sa=2, sb=2)
        for k in range(job.n):
            image.setdefault(job.a + job.sa * k, ONE if i == 0 else 0x7f80)
            image.setdefault(job.b + job.sb * k, ONE if i == 0 else 0x8080)
        image[job.d] = 0xfffffff0 if job.flags & 1 else ONE
        jobs.append(job)
    yield 'bounds', 0, image, set(), jobs

    bad_fields = [dict(n=0), dict(n=2, a=4095), dict(n=2, b=4095),
                  dict(n=255, sa=255), dict(n=255, sb=255),
                  dict(a=4094, n=2, sa=2), dict(b=4094, n=2, sb=2),
                  dict(a=4095, n=255, sa=255, flags=1)]
    bad_fields += [dict(flags=f) for f in [5, 9, 17, 31, 32, 64, 128, 255]]
    jobs = [replace(layout(i), **fields) for i, fields in enumerate(bad_fields)]
    yield 'invalid', 0, {job.d: 0xa5ad0000 + i for i, job in enumerate(jobs)}, set(), jobs

    # Each descriptor has a single failing cause. Include failure on a later
    # term, too-small and too-large exact results, and finite BF16 overflow.
    failures = [
        (1, ONE, ONE, ONE, 0), (ONE, 0x807fffff, ONE, ONE, 0),
        (0x7fc12345, ONE, ONE, ONE, 0), (ONE, 0xff800000, ONE, ONE, 1),
        (0x7f7f8000, ONE, ONE, ONE, 0), (ONE, 0xff7fffff, ONE, ONE, 0),
        (ONE, ONE, 1, ONE, 0), (ONE, ONE, 0x7fc00000, ONE, 0),
        (ONE, ONE, ONE, 1, 0), (ONE, ONE, ONE, 0x7f800000, 0),
        (0x00800000, HALF, 0, ONE, 0), (0x7f7f0000, 0x40000000, 0, ONE, 0),
        (0x80800000, HALF, 0, ONE, 0), (0xff7f0000, NEG, 0x7f7fffff, ONE, 0),
        (ONE, ONE, ONE, 0x80000001, 0), (0x007fffff, ONE, ONE, ONE, 1),
    ]
    jobs, image = [], {}
    for i, (a, b, d, g, late) in enumerate(failures):
        job = layout(i, flags=18, n=late + 1)
        image.update({job.a: ONE, job.b: ONE, job.d: d, job.g: g})
        image[job.a + late], image[job.b + late] = a, b
        jobs.append(job)
    yield 'numeric', 0, image, set(), jobs

    # All parity targets are multiples of 16, hence bank zero in either map.
    jobs, image, corrupt = [], {}, set()
    for i in range(16):
        job = layout(i, n=3, sa=16, sb=16, flags=3 if i % 4 != 3 and i >= 8 else 18)
        job = replace(job, g=job.a + 48)
        for k in range(job.n):
            image[job.a + 16 * k], image[job.b + 16 * k] = ONE, NEG
        image.update({job.d: ONE, job.g: HALF})
        corrupt.add((job.d, job.a + 16, job.b + 32, job.g)[i % 4])
        jobs.append(job)
    yield 'parity', 0, image, corrupt, jobs


def vectors():
    groups = list(cases())
    lines = [str(len(groups))]
    counts = Counter()
    for kind, reset, image, corrupt, jobs in groups:
        assert len(jobs) in (16, 32) and len({j.d for j in jobs}) == len(jobs)
        assert all(addr % 16 == 0 for addr in corrupt)
        lines.append(f'{len(jobs)} {reset} {len(image)}')
        for addr, data in sorted(image.items()):
            lines.append(f'{addr} {data:08x} {int(addr in corrupt)}')
        results = []
        for job in jobs:
            status, data = job.evaluate(image, corrupt)
            assert status == {'invalid': 1, 'numeric': 2, 'parity': 3}.get(kind, 0)
            if reset == 4:
                status = 3
            lines.append(f'{job.packed():020x} {status} {data:08x}')
            results.append(data)
            if reset in (0, 4):
                counts[kind] += 1
                if status == 0:
                    mode = 'dot2' if job.flags & 1 else 'bf16'
                    counts[mode + '_descriptors'] += 1
                    counts[mode + '_terms'] += job.n
            else:
                counts['flush_descriptors'] += 1
        if kind == 'rounding':
            assert results == [ONE, 0x3f820000, NEG, 0xbf820000, ONE, ONE + 2,
                               0, ONE, 32752, (-32512) & MASK, 0x407f0000,
                               0, ONE, 0, 0, 0x3c000000]
    return ('\n'.join(lines) + '\n').encode('ascii'), dict(counts)
