# Resident projection simulator

[run.py](run.py) models one matrix-vector projection at a time on 1, 2, 4, 8, 16 or 32 independent islands. Each island has eight cores that support DOT2 and BF16, eight request ports and eight single-ported SRAM banks. The modeled core count spans 8 to 256. All cores use the same arithmetic mode within a run. Inputs are synthetic and fixed across all schedules.

| Input width | Output width | Arithmetic | Tiles per output | Scalar products per run |
| ---: | ---: | --- | ---: | ---: |
| 1,024 | 1,024 | DOT2 | 16 | 1,048,576 |
| 1,024 | 3,072 | BF16 | 32 | 3,145,728 |
| 896 | 896 | DOT2 | 14 | 802,816 |

The first two cases divide evenly at every scale. The 896-output case leaves half the islands with one less group at 256 cores. The dimensions describe projection shapes only. The CUDA kernel does not load a language model.

## Reproduce

From the release root, the first two commands use Python 3.11 or newer and its standard library. The last two also require an NVIDIA GPU, NumPy and a CuPy build compatible with the installed CUDA runtime. Use separate output paths to keep the original evidence intact.

```sh
python -B -S sim/run.py --cpu --output cpu-check.json
python -B -S sim/audit.py --results cpu-check.json
python -B sim/run.py --gpu --output cuda-check.json
python -B -S sim/audit.py --require-gpu --results cuda-check.json
```

With no output path, the runner writes `results.json` beside itself. With no results path, the audit reads that file. GPU mode fails on a missing dependency or device and on any mismatched output or counter. The kernel source is embedded in the runner. No network or checkpoint download is required.

## Work and clock

Each group contains eight adjacent output rows. Island *i* processes group *i*, then group *i + number of islands*, and so on. Its cores advance together at tile boundaries. The slowest island determines elapsed model cycles. The GPU uses one thread block per active island per schedule, with eight participating threads. The grid batches all 18 schedules of one shape. CUDA may time-share the physical GPU across blocks.

Every island contains a 4,096-word store. Before a tile, each core receives a private copy of its 32 input and 32 weight words. Each term consumes an A read and a B read in order. The arithmetic result is available immediately on the B grant. Each tile writes a partial sum to D. Tiles after the first read D before starting. One grant moves one 32-bit word. A core offers at most one request per modeled cycle, holding it until granted. A bank awards one grant per cycle, starting its priority scan at core zero and resuming after the last winner across idle cycles, tiles and groups.

These assumptions take the bank function, port arbitration and arithmetic formats from R5. The clock counts grants and contention under a simplified issue model. It excludes staging, host traffic, inter-island communication, command dispatch, extra contexts, arithmetic latency, reply handshakes, parity, power and physical timing. No end-to-end RTL, silicon throughput or energy estimate follows from these counts.

## Bank layouts

For core `c` and term `t` from 0 to 31, the A address is `64*t + lane`. B adds 2,048 words. All addresses fit the local store. Unused words are intentional in this contention test.

| Mapping | Lane | D | Bank |
| --- | --- | --- | --- |
| `spread_low` | `c` | `32+c` | `addr & 7` |
| `collide_low` | `8*c` | `1+8*c` | `addr & 7` |
| `collide_xor` | `8*c` | `1+8*c` | `(addr ^ (addr >> 3)) & 7` |

With the two distributed layouts a tile takes 65 cycles plus one for a seed read. With clustered low-bit addressing the 512 operand reads serialize at bank zero. Stores use bank one and can overlap the last reads. The tile then takes 513 cycles plus one for a seed read. The XOR result depends on the chosen pitch. Other strides can introduce conflicts under XOR.

| Workload | 8 cores, distributed | 256 cores, distributed | 256 cores, colliding | 256 cores, XOR |
| --- | ---: | ---: | ---: | ---: |
| 1,024 to 1,024 DOT2 | 135,040 | 4,220 | 32,892 | 4,220 |
| 1,024 to 3,072 BF16 | 810,624 | 25,332 | 197,364 | 25,332 |
| 896 to 896 DOT2 | 103,376 | 3,692 | 28,780 | 3,692 |

The first two modeled elapsed times fall by a factor of 32 when the number of independent islands grows by 32. The last falls by a factor of 28. At 256 cores, the busiest cores receive four rows and the others three. This idealized scaling assumes independent, preloaded SRAM for each island. Aggregate SRAM and bank bandwidth grow with island count.

## Arithmetic and evidence

SHAKE-256 expands the public shape and mode label into bytes for an input vector and a row-major weight matrix. DOT2 maps each byte to a signed value by subtracting 128. It packs adjacent pairs into the low 16 bits and accumulates both signed products in a 32-bit word. The maximum absolute sum is bounded by 16,777,216. BF16 maps the low nibble to integers from -8 through 7. The kernel stores the BF16 bits in the high half of each FP32 operand, then performs FP32 fused multiply-add. The maximum absolute partial sum is 65,536. Every product and partial sum is exactly representable. Fractional rounding, special values and overflow are outside this test.

The Python reference directly computes each scalar dot product with arbitrary-precision integers. A separate queue model drains per-core bank requests using cyclic distances. For each of 54 runs the GPU path compares every output and all core records with the two CPU references before saving the summary. That covers 89,856 output comparisons across schedules, representing 4,992 distinct projection outputs.

- `cycles` is the maximum island duration. `grants` and `stalls` sum successful transfers and denied requests over all cores. Waiting at a barrier contributes to elapsed cycles only. `outputs_per_core` gives the minimum and maximum row counts.
- `output_sha256` hashes the output vector as little-endian signed 32-bit integers. `runs_sha256` covers the ordered outputs and active core records for every schedule. Each record contains five little-endian unsigned words for groups, cycles, grants, stalls and a rolling fingerprint of that bank's winner sequence. A fingerprint is a compact regression check and can collide.
- `cuda.kernel_ms` gives one CUDA event interval per shape for all 18 schedules together. It excludes compilation, array transfers and CPU verification. This is host GPU simulation time. It cannot be used to time an individual simulated core count.
- [audit.py](audit.py) regenerates deterministic evidence offline, checks the analytic cycle, grant and stall counts, and injects 11 faults including a changed output and corrupted arbitration fingerprint. CUDA metadata is checked for structure and plausible positive durations. Offline replay cannot authenticate a device or remeasure elapsed time.
