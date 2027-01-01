"""M12 R6 resident projection simulator. GPU mode needs CuPy. CPU mode uses stdlib."""
import argparse
import hashlib
import json
import struct
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHAPES = ((1024, 1024, "DOT2"), (1024, 3072, "BF16"), (896, 896, "DOT2"))
MAPS = ("spread_low", "collide_low", "collide_xor")
ISLANDS = (1, 2, 4, 8, 16, 32)
TILE = 32

# One CTA models one island for its entire lifetime, including successive tiles.
CUDA = r"""
__device__ __forceinline__ int decode(unsigned char x, int bf) {
    return bf ? int(x & 15) - 8 : int(x) - 128;
}
__device__ __forceinline__ int pack(const unsigned char *p, int bf) {
    if (bf) return __float_as_int(float(decode(p[0], 1))) & 0xffff0000u;
    return (decode(p[0], 0) & 255) | ((decode(p[1], 0) & 255) << 8);
}
__device__ __forceinline__ int sx(int word, int shift) {
    return (((word >> shift) & 255) ^ 128) - 128;
}
extern "C" __global__ void project(const unsigned char *x, const unsigned char *w,
                                  int k, int n, int bf, int *out, unsigned *counts) {
    const int island = blockIdx.x, scale = blockIdx.y, policy = blockIdx.z;
    const int islands = 1 << scale, c = threadIdx.x;
    if (island >= islands) return;
    const int run = policy * 6 + scale;
    const int lane = c * (policy ? 8 : 1);
    const int d = policy ? lane + 1 : lane + 32;
    const int width = bf ? 1 : 2;
    const unsigned mask = 255u;
    __shared__ int mem[4096], request[8], winner[8];
    int next = 0;
    unsigned groups = 0, cycles = 0, granted = 0, stalled = 0, trace = 0;
    for (int group = island; group < n / 8; group += islands) {
        ++groups;
        const int row = group * 8 + c;
        for (int base = 0; base < k; base += 32 * width) {
            // Resident window. Stage each lane's private copies outside model time.
            for (int t = 0; t < 32; ++t) {
                int offset = base + width * t;
                mem[lane + 64*t] = pack(x + offset, bf);
                mem[lane + 64*t + 2048] = pack(w + row*k + offset, bf);
            }
            int op = base ? -1 : 0, a = 0, acc = 0;
            unsigned h = 2166136261u;
            for (;;) {
                // -1 seed, 0..63 alternating A/B, 64 store, 65 done.
                int addr = (op < 0 || op >= 64) ? d :
                           lane + (op / 2) * 64 + (op & 1) * 2048;
                int bank = (addr ^ (policy == 2 ? addr >> 3 : 0)) & 7;
                request[c] = op == 65 ? -1 : bank;
                __syncwarp(mask);
                // Thread c also acts as the arbiter for physical bank c.
                int win = -1;
                #pragma unroll
                for (int i = 0; i < 8; ++i) {
                    int p = (next + i) & 7;
                    if (win < 0 && request[p] == c) win = p;
                }
                if (win >= 0) next = (win + 1) & 7;
                winner[c] = win;
                h = (h ^ unsigned(win + 1)) * 16777619u;
                __syncwarp(mask);
                ++cycles;
                if (op != 65) {
                    if (winner[bank] != c) {
                        ++stalled;
                    } else {
                        ++granted;
                        if (op < 0) acc = mem[d];
                        else if (op == 64) mem[d] = acc;
                        else if (!(op & 1)) a = mem[addr];
                        else {
                            int b = mem[addr];
                            if (bf) acc = __float_as_int(__fmaf_rn(
                                __int_as_float(a), __int_as_float(b), __int_as_float(acc)));
                            else acc += sx(a, 0)*sx(b, 0) + sx(a, 8)*sx(b, 8);
                        }
                        ++op;
                    }
                }
                if (__all_sync(mask, op == 65)) break;
            }
            trace = trace * 65599u + h;
        }
        out[run*n + row] = bf ? int(__int_as_float(mem[d])) : mem[d];
    }
    unsigned *record = counts + ((run*32 + island)*8 + c)*5;
    record[0] = groups;
    record[1] = cycles;
    record[2] = granted;
    record[3] = stalled;
    record[4] = trace;
}
"""


def inputs(k, n, mode):
    seed = f"X288-M12-R6/{k}/{n}/{mode}".encode()
    raw = hashlib.shake_256(seed).digest(k + k * n)
    return raw[:k], raw[k:]


def reference(x, w, mode):
    """Scalar mathematical projection, no packing or SRAM address logic."""
    table = [i - 128 if mode == "DOT2" else i % 16 - 8 for i in range(256)]
    vector = [table[i] for i in x]
    k = len(x)
    return [sum(a * table[b] for a, b in zip(vector, w[j:j+k]))
            for j in range(0, len(w), k)]


@lru_cache(None)
def schedule(policy, seeded, priority):
    """Independent discrete-event oracle. Build full request queues then drain."""
    queues = []
    for core in range(8):
        start = core if policy == "spread_low" else 8 * core
        dest = start + (32 if policy == "spread_low" else 1)
        addresses = [start + 64*t + offset for t in range(TILE) for offset in (0, 2048)]
        addresses = ([dest] if seeded else []) + addresses + [dest]
        if policy == "collide_xor":
            banks = [(a % 8) ^ ((a // 8) % 8) for a in addresses]
        else:
            banks = [a % 8 for a in addresses]
        queues.append(banks[::-1])
    head = list(priority)
    stalls = [0] * 8
    fingerprints = [2166136261] * 8
    elapsed = 0
    while any(queues):
        elapsed += 1
        contenders = [[] for _ in range(8)]
        for core, queue in enumerate(queues):
            if queue:
                contenders[queue[-1]].append(core)
        for bank, offers in enumerate(contenders):
            winner = -1
            if offers:
                winner = min(offers, key=lambda p: (p - head[bank]) % 8)
                head[bank] = (winner + 1) % 8
                queues[winner].pop()
                for p in offers:
                    stalls[p] += p != winner
            fingerprints[bank] = ((fingerprints[bank] ^ (winner + 1)) * 16777619) % 2**32
    return elapsed, stalls, fingerprints, tuple(head)


@lru_cache(None)
def island_model(policy, tiles, groups):
    priority = (0,) * 8
    cycles = 0
    stalls = [0] * 8
    trace = [0] * 8
    for _ in range(groups):
        for part in range(tiles):
            duration, delays, signatures, priority = schedule(policy, part > 0, priority)
            cycles += duration
            for i in range(8):
                stalls[i] += delays[i]
                trace[i] = (trace[i] * 65599 + signatures[i]) & 0xffffffff
    grants = groups * (tiles * (2 * TILE + 2) - 1)
    return [[groups, cycles, grants, stalls[i], trace[i]] for i in range(8)]


def check_run(actual, expected, label):
    if actual != expected:
        first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b), None)
        if first is None:
            raise ValueError(f"{label} length {len(actual)} != {len(expected)}")
        raise ValueError(f"{label} index {first}: {actual[first]} != {expected[first]}")


def evaluate(k, n, mode, x, w, device_data=None):
    outputs = reference(x, w, mode)
    tiles = k // (TILE * (2 if mode == "DOT2" else 1))
    records = hashlib.sha256()
    rows = []
    for policy in MAPS:
        for islands in ISLANDS:
            counts = []
            for island in range(islands):
                groups = len(range(island, n // 8, islands))
                counts.extend(island_model(policy, tiles, groups))
            values = outputs
            if device_data is not None:
                gpu_out, gpu_counts = device_data
                run = len(rows)
                label = f"{k}x{n} {mode} {policy} {8 * islands}"
                values = gpu_out[run]
                actual = gpu_counts[run]
                check_run(values, outputs, label + " output")
                check_run(actual, counts + [[0] * 5] * (256 - len(counts)), label + " counters")
                counts = actual[:len(counts)]
            records.update(struct.pack(f"<{n}i", *values))
            for record in counts:
                records.update(struct.pack("<5I", *record))
            jobs, cycles, grants, lost, _ = zip(*counts)
            rows.append(dict(mapping=policy, cores=islands * 8, cycles=max(cycles),
                             grants=sum(grants), stalls=sum(lost), outputs_per_core=[min(jobs), max(jobs)]))
    return dict(k=k, n=n, mode=mode, products=k*n, tiles_per_output=tiles,
                output_sha256=hashlib.sha256(struct.pack(f"<{n}i", *outputs)).hexdigest(),
                runs_sha256=records.hexdigest(), rows=rows)


def gpu_backend():
    import cupy as cp
    import numpy as np
    rt = cp.cuda.runtime
    prop = rt.getDeviceProperties(rt.getDevice())
    name = prop["name"]
    info = dict(device=name.decode() if isinstance(name, bytes) else str(name),
                capability=f"{prop['major']}.{prop['minor']}", cupy=cp.__version__,
                runtime=rt.runtimeGetVersion(), driver=rt.driverGetVersion(), kernel_ms=[])
    kernel = cp.RawKernel(CUDA, "project", options=("--std=c++17",))
    kernel.compile()

    def launch(k, n, mode, x, w):
        dx, dw = [cp.asarray(np.frombuffer(buf, dtype=np.uint8)) for buf in (x, w)]
        out = cp.zeros((18, n), dtype=cp.int32)
        counts = cp.zeros((18, 256, 5), dtype=cp.uint32)
        start, stop = cp.cuda.Event(), cp.cuda.Event()
        start.record()
        kernel((32, 6, 3), (8,), (dx, dw, np.int32(k), np.int32(n),
                                  np.int32(mode == "BF16"), out, counts))
        stop.record()
        stop.synchronize()
        info["kernel_ms"].append(round(float(cp.cuda.get_elapsed_time(start, stop)), 6))
        return out.get().tolist(), counts.get().tolist()

    return info, launch


def build(gpu=False, verbose=False):
    info, launch = gpu_backend() if gpu else (None, None)
    if verbose and info:
        print("CUDA", info["device"], "CuPy", info["cupy"], flush=True)
    cases = []
    for k, n, mode in SHAPES:
        x, w = inputs(k, n, mode)
        device_data = launch(k, n, mode, x, w) if launch else None
        case = evaluate(k, n, mode, x, w, device_data)
        cases.append(case)
        if verbose:
            print(f"{mode} {k}x{n} | 18 runs | {18*n:,} outputs | "
                  f"256-core cycles {[r['cycles'] for r in case['rows'] if r['cores'] == 256]}",
                  flush=True)
    source = Path(__file__).read_text(encoding="utf-8").encode()
    return dict(schema="x288.m12.r6.sim.v1", backend="cuda" if gpu else "cpu",
                source_sha256=hashlib.sha256(source).hexdigest(), cuda=info, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gpu", action="store_true")
    mode.add_argument("--cpu", action="store_true")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    result = build(args.gpu, True)
    payload = json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n"
    args.output.write_bytes(payload.encode())
    print(f"PASS {result['backend']} | 54 runs | {args.output} | {len(payload)} bytes")


if __name__ == "__main__":
    main()
