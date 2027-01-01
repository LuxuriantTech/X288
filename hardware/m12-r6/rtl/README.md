# Multi-island RTL

[m12_fabric.v](m12_fabric.v) connects 1 to 32 independent R5 dispatchers to one synchronous command port. Each island contains eight mixed cores, 32 descriptor contexts and eight SRAM banks. Each bank instantiates a 512 × 32 data model and a 512 × 8 parity model. All islands run in the same event-driven simulation. At 32 islands the design has 256 cores, 1,024 contexts, 256 banks, 512 KiB of data and 128 KiB of parity.

The [R5 subset](r5/) retains the original files, [notice](r5/NOTICE), [license](r5/LICENSE) and [IHP provenance](r5/memory/models/provenance.json). [SHA256SUMS](r5/SHA256SUMS) contains the corresponding lines from the R5 archive. Only the compute and memory dependencies are included. References to other R5 artifacts in its notice apply to that release.

## Transaction contract

Set the **ISLANDS** parameter at elaboration. Island zero occupies the low mask bit. All pins are synchronous to the rising clock edge. A transfer requires valid and ready together outside reset. Hold the request stable through acceptance. The fabric holds the response through consumption and blocks new requests in the meantime. One request may launch many independent island operations.

| req_op | Operation | Effect on selected islands |
| ---: | --- | --- |
| 0 | WRITE | Store the low 32 payload bits at req_addr on every selected island. |
| 1 | READ | Return the word at req_addr. Select exactly one island. |
| 2 | COPY | Read req_addr on island req_source, then write that word to req_dest on every selected island. A source error suppresses the writes. |
| 3 | SUM | Return the sum of the selected req_addr words modulo 2^32. The binary tree adds integer bit patterns. |
| 4, 5 | PUSH0, PUSH1 | Submit the same 80-bit descriptor to each selected R5 dispatcher on stream 0 or 1. Forward req_last as the stream barrier. |
| 6 | FENCE | Wait until both streams are idle on all selected islands. Return the selected sticky fault bitmap. |
| 7 | Reserved | Reject before issuing work. |

All operations require a nonempty 32-bit req_mask with no absent islands. COPY additionally requires a present five-bit source. Overlap between source and destinations is allowed. Word addresses are 12 bits local to an island. Memory commands wait for both streams on the affected islands, including the COPY source. Other islands can continue computing. PUSH acknowledges admission once per target, even when some targets are blocked. Its reply precedes execution completion. Use a FENCE for status and dependency ordering. In particular, avoid unordered writes and read-after-write hazards across outstanding descriptors.

The two-bit rsp_code reports success (0), rejected fabric request (1), memory error (2) or a fenced execution fault (3). Only READ, SUM and FENCE return data. The fault bits remain set until reset. Inspecting memory after an execution fault is allowed. Active-high synchronous reset flushes commands, outstanding operations and replies. It preserves committed SRAM writes. There is no rollback guarantee for a partially completed multicast. Initialize every operand before reading it.

### Descriptor fields

| Bits | Meaning |
| --- | --- |
| 11:0, 23:12 | A and B word addresses |
| 35:24, 47:36 | Destination D and gate G |
| 55:48 | Term count, 1 to 255 |
| 63:56, 71:64 | Unsigned A and B strides in words |
| 79:72 | Bit 0 selects signed DOT2, bit 1 seeds from D, bits 2 to 4 negate A, apply ReLU and gate by G. Bits 5 to 7 are reserved. |

DOT2 accepts flags 1 or 3. Each term multiplies the two signed byte pairs in the low halves of A and B, then adds both products to a wrapping 32-bit accumulator. Floating mode rounds FP32 operands to BF16, nearest with ties to even, and accumulates in FP32. Inputs must be normal finite values or signed zeros, and rounded operands must remain finite. Crossing a local address boundary is invalid. The R5 quad checks the descriptor at execution.

## What the regression measures

| Islands | Cores with both arithmetic types checked | DOT2 issues | BF16 issues | Peak simultaneous arithmetic issues | Whole test cycles |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 8 | 64 | 32 | 2 | 903 |
| 3 | 24 | 192 | 96 | 6 | 1,078 |
| 8 | 64 | 512 | 256 | 16 | 1,503 |
| 32 | 256 | 2,048 | 1,024 | 64 | 3,539 |

The matrix command window lasted 154 cycles at every size. Both arithmetic types issued in 19 common cycles. In the 32-island run, all 256 cores held outstanding work together at peak. The test read and checked 512 individual output words and eight reduced sums.

[The testbench](tb.sv) drives the public fabric interface. Its internal probes count real R5 pipeline handshakes and inspect status. One deliberate data-bit flip in the IHP behavioral array tests parity containment. All ordinary inputs and outputs travel through the host port.

Each island receives eight rows of signed byte pairs and a different two-element vector repeated over eight terms. Each core computes a row using eight DOT2 commands. In parallel, a BF16 job uses a multiplier copied from the highest island to all islands. Four products of (row + 1) and −1.5 give an exact FP32 result for every row. The testbench reads back **both results per core** and checks the eight integer reductions. The Python audit independently checks the reduced values using a closed-form sum and the floating results using IEEE binary32 packing.

A second sequence places a barrier on island zero before a multicast. Other targets can accept early. The test also covers invalid masks and operations, a failed descriptor with no destination write, error isolation, blocked responses, reset during a held reply and reset while a fence waits on active cores. Four separate temporary mutations drop a held reply, replace addition with XOR, forward a corrupt copy source and clear the fault bitmap. The replay requires all four to fail.

The [captured counters](results.json) separate the interval from first matrix command through fence response (**region**) from the whole test (**cycles**), which includes preload, individual readout and fault tests. **peak_live** counts cores holding at least one descriptor. **peak_mac** counts cores accepting a DOT2 or BF16 operation on one edge. **concurrent** counts edges accepting both types somewhere in the array. Total work increases with island count. Matching region lengths indicate parallel execution under this broadcast pattern. They do not measure speedup on a fixed model.

The fabric has centralized fanout, a combinational reduction tree and one outstanding host transaction. This experiment provides functional evidence only. Physical timing, routing, power, clock distribution and an external memory system remain open. No large-model accuracy or throughput figure is derived from this directed RTL test.

## Replay

Run from the R6 directory with Python 3.11 or newer. The archive check uses the standard library. Live replays need Icarus Verilog and vvp on PATH. The recorded simulation used Icarus 13.0 with SystemVerilog 2012 and the FUNCTIONAL macro models.

~~~sh
python -B -S rtl/audit.py
python -B -S rtl/audit.py --rtl
python -B -S rtl/audit.py --full
~~~

The short replay runs 8 and 24 cores and four negative controls. The full replay adds 64 and 256 cores. It compiles each case separately in a temporary directory, sequentially. Allow several minutes for full elaboration and simulation. The script compares fresh results with the archived numerical checks and cycle counters.
