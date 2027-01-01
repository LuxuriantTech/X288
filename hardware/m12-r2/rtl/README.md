# X288 M12 R2 | 64-core chiplet RTL

[m12_chiplet.v](m12_chiplet.v) is a synthesizable Verilog-2005 test vehicle for one compute die. One command starts **64 independent signed INT8 dot products**. Each hardware core has its own multiplier, accumulator, operand shift register and state machine. Three arbiters connect those cores to separate external memory ports. The bank peers live in [the simulation bench](tb_chiplet.sv).

## Reproduce the evidence

Run from this directory. The source and test data are self-contained. Python 3.10 or later is recommended.

```sh
python -B -S audit.py
python -B verify.py
python -B verify.py --synth --output rerun.json
```

The first command needs only the Python standard library. It regenerates inputs and checks source hashes, expected numerical digests, case coverage, transaction counts, timing relationships, mutation results and synthesis arithmetic in [results.json](results.json). It checks consistency of archived evidence. It does not execute hardware tools.

The second command requires Icarus Verilog and vvp. It compiles the design and bench, runs all cases, then compiles and runs three intentionally damaged copies in a scratch directory. The third command also requires Yosys or YoWASP Yosys. Add `--work scratch` to retain generated inputs, intermediate files and the synthesis log. The program writes the report only after the requested checks succeed. The checked-in run used Icarus 13.0 and Yosys 0.72. Source digests normalize line endings to LF.

## Command and data format

The top module is `m12_chiplet`. All transfers use the rising clock edge. A producer holds valid and payload stable until acceptance. Bit slices are packed with index zero at the least significant end.

| Interface | Contract |
| --- | --- |
| `cmd_valid`, `cmd_ready`, `cmd_base[37:0]`, `cmd_beats[4:0]` | Submit one 256-byte-aligned frame of 64 records. Each record spans 256 bytes. All cores use the same count of 1 through 31 input beats. |
| `req_valid`, `req_ready`, `req_write`, `req_parity` | One bit per group. The three groups arbitrate independently, lock stalled offers and each accept at most one outstanding transaction. |
| `req_addr`, `req_wdata` | Packed arrays with one 36-bit group byte offset and one 64-bit word per group. Reads drive zero write data. |
| `rsp_valid`, `rsp_ready`, `rsp_error`, `rsp_parity`, `rsp_rdata` | Each read and write needs exactly one reply, arriving at least one cycle later. A pending group accepts a reply immediately and routes it to the recorded owner. |
| `done_valid`, `done_ready`, `status[1:0]`, `failed[63:0]` | A completion remains stable until consumed. Status 0 indicates success, 1 rejects a descriptor before memory traffic, 2 reports failed cores in a bitmap. |
| `drain`, `drained`, `reset` | Drain blocks new commands, allows active work to finish and waits for completion acceptance. Synchronous reset discards the command and outstanding transactions. Peers must cancel pending replies on the same reset. Completed memory writes persist. |

For core `i`, the record begins at `cmd_base + 256*i`. Input word `j` begins at byte offset `8*j`. Each little-endian 64-bit word contains four adjacent signed byte pairs in the order `x0 y0 x1 y1 x2 y2 x3 y3`. The core performs one signed 8 by 8 multiply-accumulate per compute cycle. Its 32-bit accumulator covers 124 products of magnitude at most 16,384. A successful core stores the sign-extended 64-bit result in the final word at offset 248. Gaps between the inputs and output remain untouched.

Request parity equals the XOR reduction of write flag, address and data. Response parity covers the original write flag and address, response error and response data. The peer must return defined data on write acknowledgements and faults. A failed reply terminates its owning core. Other cores finish independently. Parity detects odd-bit changes in the covered fields. It provides no correction, replay or guarantee against even-bit changes. A real write might already have committed before a damaged acknowledgement arrives. The test peer suppresses writes when it injects a write rejection.

## Exact local addressing

The chiplet uses a local stream of **144,000,000,000 bytes**, or about 134.11045 GiB. Three groups each cover exactly 48,000,000,000 bytes. This models one quarter of a decimal 576 GB package. Package-level quadrant routing and the mesh sit outside this module.

For local byte address `a`, divide by 256 to obtain a line and byte position. Divide the line by three to obtain the row and group remainder. The group offset is `256*row + position`. The test peer independently reconstructs the original byte as `256*(3*row + group) + position` and checks the frame and exact word order. The top shares the starting quotient and remainder across all cores. A rounded-up fixed reciprocal implements division by three. Its error before truncation stays below 1/6 for an unsigned 30-bit line. The largest fractional part of a true quotient is 2/3, so rounding cannot change the integer part.

The last legal frame begins at byte 143,999,983,616 and ends at byte 143,999,999,999 inclusive. Its final three stores exercise offset 47,999,999,992 in all three groups. The validity test compares the starting address directly to the largest valid base to avoid wraparound. The two-level memory model uses bounded RAM for one frame and computes full offsets for each transaction. It allocates no physical HBM.

## Differential checks

[oracle.py](oracle.py) computes every expected result with Python integers and generates deterministic packed operands. Extremal input pairs include both signs. The bench checks every read sequence, returned word use through the final result, destination, accepted store data, final memory image, request parity, arbitration order for the initial round, stalled payloads, response ownership, drain and completion. Service cycles start immediately after command acceptance and end when the completion becomes visible. They exclude four additional cycles of completion backpressure and its acknowledgement.

| Case | Reads | Writes issued | Service cycles | Peak simultaneous accepts |
| --- | ---: | ---: | ---: | ---: |
| 64 cores, 32 pairs per core, ideal peer | 512 | 64 | 397 | 3 |
| Identical operands, request stalls and delayed replies | 512 | 64 | 817 | 3 |
| Base rotation by one stripe, 4 pairs per core | 64 | 64 | 220 | 2 |
| Base rotation by two stripes, 52 pairs per core | 832 | 64 | 1,183 | 3 |
| Last full frame, 124 pairs per core | 1,984 | 64 | 2,656 | 3 |
| Read, write and parity faults | 437 | 62 | 657 | 3 |

The ideal case checks 2,048 multiply-accumulates. Its busiest port serves 22 cores with nine transfers each. At two cycles per transfer plus one completion cycle this gives 397 cycles. The stalled case holds group 0 back for the first 60 cycles while the other groups proceed. The last-frame case checks 7,936 multiply-accumulates.

The fault case rejects a read for core 5, a write for core 31 and response parity for core 63. The other 61 results must match the oracle. A separate reset case cancels two accepted transactions and one stalled offer. Five commands exercise misalignment, zero length, a one-record tail overrun, a base at the exclusive limit and a near-wrap base. Each is rejected with zero traffic. These twelve cases provide finite simulation coverage.

Three negative controls modify scratch copies of the RTL. Subtracting each product must trigger a CPU mismatch. Inverted request parity must trigger an integrity error. Ignoring response parity must cause a completion mismatch. A compiler failure or an unrelated simulation failure does not count as a successful negative control.

## Synthesis and scope

Hierarchical generic synthesis with ABC disabled reported 64 instances of `m12_core` and three of `m12_group`. The combined count is **106,599 primitives** from 4,103 at the top level, 64 times 1,282 per core and three times 6,816 per group. Yosys structural checks reported zero problems. These figures exclude the testbench and external memory.

Each core is a fixed-function integer engine. A production GPU would also require instruction fetch, warps, register files, caches, virtual memory, floating-point tensor and vector execution, barriers, coherence, host software and many other functions. The external ports are logical transaction interfaces. DRAM scheduling, PHY training, ECC, package links, timeouts, clock crossings, timing closure and physical sign-off remain open. No silicon frequency, bandwidth, power, area or full-model inference result follows from these cycle counts.
