# M12 / Feeding both BF16 pipes

**A scheduled reuse case clears the bank-port screen.** A direct stream of fresh input through the two panel banks still fails by 32×. The proposed path buffers A in registers and streams B directly from shared memory. It requires a broadcast path, all 32 shared reads on an issue tick, and two local accumulator sets. No new SRAM bank appears in the floorplan. The local accumulator cells, interconnect and control still need physical implementation.

[Executable schedule](feed.py) · [Measured simulation counters](feed.json) · [Tests](test_feed.py) · [Existing die plan](README.md)

## Work per core

Compute C = A × B with M = 64, K = 64 and N = 256. Inputs are BF16 and results are FP32. Inputs start prepacked in local L2. Each pair of pipes processes a 16 × 32 output tile. Pipe 0 owns its left 16 columns and pipe 1 its right 16. One issue per pipe takes a 16 × 4 A fragment and a 4 × 16 B fragment, accumulating 1,024 MACs per pipe. Both share the same A fragment.

Visit four 16-row blocks, each covering eight consecutive 32-column pairs. Hold each pair locally for all 16 K groups, then switch to the next accumulator set. The previous pair drains one 32-element FP32 row per tick. The two pipes each issue 512 times for a combined 1,048,576 MACs. Endpoints of the timed interval are the first packed L2 read and the last result write to L2. Packing, DMA, HBM traffic, arbitration, cache misses and concurrent workload activity are outside it.

| Resource | Occupied payload | Organization and peak port use |
| --- | ---: | --- |
| L2 slice | 104 KiB of 512 | A 8 KiB, B 32 KiB, C 64 KiB. 16 banks × 64 bits, each 1RW. Peak 128 B/tick, reads and writes in separate phases. |
| Panel | 8 KiB of 16 | Two 1R1W banks, each storing 512 words of A. Two 64-bit words move per tick. |
| RF | 4 KiB of 256 | Two A pages of 16 banks × 16 words, each 2 KiB. One read from each of banks 0..15 plus one write each to two of them on a different page. Placed port type 2R1W. |
| Shared | 32 KiB of 128 | One 64-bit word per bank per issue across 32 banks, holding 128 rows of prepacked B per bank. All 32 read ports are consumed. |
| Local partials | 4 KiB extra logical state | Two alternating 16 × 32 FP32 arrays, each split into two 16 × 16 halves. One set updates all 512 lanes, the other supplies one row per drain tick. |

### Why the panel can keep up in this case

The fresh case needs 2 × (16 × 4 + 4 × 16) × 2 = 512 bytes per paired issue. Panel capacity is 16 bytes/tick. Here one 2 KiB A block is read in 128 ticks while the previous block is used for eight pairs × 16 K steps. Each 128-byte A fragment is read from the RF eight times and broadcast to both pipes. The entire B tile remains in shared memory across the four row blocks. Each paired issue consumes **128 bytes of A from RF and 256 bytes of B from shared memory**, with 512 logical input bytes after A fan-out. This requires at least a 1,024-bit RF path with two destinations and a 2,048-bit shared path in addition to the panel-to-RF feed. Data widths exclude ECC and control. Decreasing N, reducing shared ports or consuming A with fewer columns can break the overlap.

Packed layout uses 64-bit payload words. L2 stripes word index modulo 16 over the banks. Word ranges [0,1024), [1024,5120) and [5120,13312) hold A, B and C. A words group four adjacent K elements for one row, with the 16 rows consecutive per K step. B words group four K elements for one column with 32 columns consecutive. For pair number p, shared bank j reads row 16 × (p mod 8) + k. RF bank i reads row 16 × (floor(p/8) mod 2) + k, for k in 0..15. Each output row uses 16 L2 banks, each holding two FP32 values. The simulation checks every access for bounds, bank ports and same-word read/write conflicts.

## Timing experiments

The abstract SRAM model delivers operands in the requested issue slot. No additional read latency, scoreboard delay or backpressure is charged. The feedback interval F is the minimum distance between updates of a partial sum in this schedule. Every pair reserves 16F ticks including its final feedback delay. The model introduces no independent tile interleaving to hide a longer feedback dependency.

| Phase in ticks | F = 1 | F = 4 |
| --- | ---: | ---: |
| B from L2 to shared, 128 B/tick | 256 | 256 |
| A from L2 to panel, 16 B/tick | 512 | 512 |
| First A page to RF, 16 B/tick | 128 | 128 |
| 32 pairs, overlapping three subsequent A page fills and 31 result drains | 512 | 2,048 |
| Last result drain | 16 | 16 |
| **Total** | **1,424** | **2,960** |
| Active issue fraction within compute phase | 100% | 25% |
| Active issue fraction across timed interval | 35.96% | 17.30% |

The recurring issue limit is especially demanding. The active accumulator set must read and update 16,384 bits per paired issue, distributed across 512 lanes. One-tick feedback is an optimistic trial. During overlap, the alternate set sends another 1,024 bits per tick to L2. There is no independent timing evidence for either case. The results express resource reservations and dependency assumptions, with no projected clock, application throughput or speedup.

## Footprint and falsification

The placed banks accommodate the specified payloads and schedule. If the entire remaining 0.160124 mm² tile margin can accept logic at 65% utilization, it permits about **104,081 µm² of additional cell area**. Charging all 32,768 local state bits against that margin leaves at most **3.1763 µm² per bit** before any extra control, muxes, clocking, pipeline state, protection or interconnect cost. This conservative incremental charge excludes any credit for accumulation support in the initial cell budget. A trial 3 µm²/bit leaves only about 5,777 µm² of useful cell area. At 4 µm²/bit the additional cells alone exceed the margin by about 26,991 µm². No register density or layout legality is inferred. The spare strip is fragmented across the die and its tile-local shape does not establish proximity to both arithmetic pipes.

The original 400 mm² budget per die reconciles 354.20 mm² of placed regions including tile margin, 22.16 mm² unassigned interior and 23.64 mm² seal. Each die has three HBM PHYs with controllers, two link endpoints with adapters and one host reservation. **24 physical port reservations** cover 12 HBM ports, eight endpoints of four bidirectional connections and four PCIe reservations. Only one PCIe endpoint is enabled, so the active port count is 21. Neither a link's two endpoints nor inactive hosts count as additional active connections.

Run the following in this directory.

~~~text
python -B feed.py --check
python -B fit.py --check
python -B -m unittest discover -s . -v
~~~

The numerical test stores each signed input numerator from −31 through 31 divided by 16 as an actual BF16 bit pattern. Reconstructed outputs round to FP32 after each four-term update. An independent integer matrix product in original row/column order computes exact numerators, then divides by 256. Even the maximum absolute numerator 64 × 31² = 61,504 is small enough for exact FP32 reconstruction. All 16,384 values matched at both feedback settings for seed 288 and at F = 2 for seed 2027. A damaged A word failed the oracle. Tests also reject port collisions and out-of-range addresses. This restricted exact case does not validate general floating-point rounding, subnormals, exceptional inputs, physical RTL or complete GEMM support.
