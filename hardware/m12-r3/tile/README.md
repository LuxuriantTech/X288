# M12 R3 ordered dot tile

[m12_tile.v](m12_tile.v) couples the unmodified [mixed-precision core](../core/README.md) to one group-local memory port. It clears an accumulator, fetches consecutive operand pairs, issues arithmetic in memory order, stores the result and waits for the write acknowledgement. It deliberately uses only context zero and waits for each arithmetic response. Independent sums are never interleaved or combined. Synthesis may prune unused contexts and control paths.

## Job format

Use rising edges of `clk`. Transfer a job with `cmd_valid && cmd_ready`. Hold valid and payload stable until acceptance on each interface. Assert synchronous active-high `reset` before first use.

| Input | Meaning |
| --- | --- |
| `cmd_base[35:0]` | Group-local byte address of one 256-byte record. Alignment is 256 bytes. The last legal base is 47,999,999,744. |
| `cmd_beats[4:0]` | Number of consecutive 64-bit input words, 1 through 31. |
| `cmd_bf16` | Select BF16 operands and FP32 accumulation with 1 or signed INT8 operands and INT32 accumulation with 0. |

A record begins at byte offset zero within the selected row. An input beat holds two BF16 pairs or four signed INT8 pairs. From least to most significant bits the fields are `x0 y0 x1 y1` for BF16 and `x0 y0 x1 y1 x2 y2 x3 y3` for INT8. The two halves of each word issue low half first. The last word at byte offset 248 receives the low 32 result bits with bit 31 replicated through bits 63:32, including for a negative FP32 value. Read the low 32 bits to recover the FP32 encoding.

BF16 starts with FP32 positive zero and rounds each fused multiply-add once to nearest, ties to even. For example, the ordered products 2^24, 1, -2^24, 1 yield 1 with sticky inexact. The intermediate sum 2^24 + 1 rounds to 2^24. Summing all four exactly before rounding would give 2. A directed case exercises that distinction with ideal and stalled memory. Integer mode adds two signed byte products per core command. At most 124 products of magnitude at most 16,384 fit in signed 32 bits. No padding or tail mask is inferred.

## Transport, status and recovery

The port follows one group of [the registered INT8 design](../engine/m12_chiplet.v). Addresses are already local to the selected group. No global address striping or arbitration is performed here.

- `req_valid && req_ready` accepts a read or a write. `req_addr` has 36 bits. `req_wdata` has 64 bits and is zero for reads. `req_parity` is the reduction XOR of `req_write`, the full address and all write data. The replicated 32 sign bits cancel in this XOR.
- Each accepted transfer requires one reply, one or more cycles later. At most one request is outstanding. `rsp_valid && rsp_ready` accepts it. `rsp_parity` covers the original write bit and address, `rsp_error` and all 64 bits of `rsp_rdata`. Supply defined data even on faults and acknowledgements.
- `done_valid && done_ready` retires a job. While blocked, `status[1:0]` and `flags[4:0]` remain stable. Flags accumulate the bitwise OR of arithmetic response flags, so bit 0 preserves any inexact event. A subsequent job clears both status and flags.
- Asserting `drain` blocks new commands. `drained` rises once there is no active job or unconsumed completion. Reset discards pending internal work, outstanding transport and completion. The peer must also cancel outstanding replies on reset. An accepted write can already have changed memory.

| Status | Meaning | Memory effect |
| --- | --- | --- |
| 0 | Success | One acknowledged result store |
| 1 | Alignment, length or range violation | No request |
| 2 | Bad reply parity or explicit bus error | Stop immediately. An erroneous write acknowledgement can follow a committed store. |
| 3 | Arithmetic fault | No result write. Inspect flags for unsupported input, overflow, underflow or command integrity failure. |

There is no automatic retry. Even numbers of bit flips can escape parity. The port represents a transaction interface without a concrete HBM controller, PHY, refresh or timing model.

## Reproduction and evidence

The Verilog-2005 synthesis sources are `../core/m12_bf16_mac.v`, `../core/m12_core.v` and `m12_tile.v`. Use top `m12_tile`. Run the following inside this directory, keeping the sibling core directory intact. The first command requires only Python 3.10 or later. The other commands require Icarus Verilog and vvp.

~~~sh
python -B -S audit.py
python -B -S audit.py --rtl
python -B -S audit.py --gate routed.v cells.v
~~~

The offline audit checks [results.json](results.json), source and input digests, independently recomputed job outcomes, length coverage and expected negative controls. Live RTL replay also compiles twelve single-change mutants and checks the first failing job and diagnostic for each. The gate option compiles the supplied netlist with its functional cell models and the same public-pin bench. It checks zero-delay behavior only. The caller must supply files for this design. For manual replay use the following commands.

~~~sh
python -B -S audit.py --vectors cases.txt
iverilog -g2012 -s tb_tile -o sim cells.v routed.v tb_tile.sv
vvp sim +CASES=cases.txt
~~~

[jobs.py](jobs.py) generates memory images for all 31 legal lengths in both modes. Its scalar integer loop consumes one signed pair at a time. The BF16 path uses the core's independent exact-rational oracle for each pair in sequence. [tb_tile.sv](tb_tile.sv) implements one 32-word RAM indexed by the accepted address, checks every request including parity and full address, services reads and acknowledgements, and verifies the final RAM image. It also checks drain, output stability and recovery after reset. The RAM commits stores when accepted, before returning an acknowledgement.

The saved RTL run covers 92 jobs in 24,223 testbench cycles, with 1,080 reads, 80 accepted stores, 2,776 stalled request cycles and 578 stalled completion cycles. There are 77 successes, four invalid descriptors, four bus failures and three arithmetic failures. Four further jobs are interrupted by reset during a pending read, computation, a blocked write offer or an unconsumed completion. The 80 stores include two with damaged acknowledgements and one followed by reset after commit. A blocked store cancelled by reset leaves the sentinel intact.

All twelve modified designs fail the pin checks. They alter half-word selection, floating order, integer pairing, destination word, reply parity, error handling, request parity, backpressure, sticky inexact and the three descriptor checks. Service counts depend on this synchronous test RAM and deliberate stalls. They establish no system bandwidth, training rate, inference latency or silicon qualification.
