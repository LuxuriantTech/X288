# M12 R3 mixed-precision micro-core

The synthesis target is [m12_core.v](m12_core.v) plus [m12_bf16_mac.v](m12_bf16_mac.v), with top module `m12_core`. One command stream uses a four-entry, 32-bit accumulator file, one BF16 multiply-accumulate lane, a signed two-product INT8 datapath and a six-entry response FIFO. All state uses the rising edge of `clk`. The core has no DMA, local tensor SRAM, instruction fetch, conversion between numeric formats or external memory controller.

The BF16 lane is copied from [M12 R2, commit 43c224c](https://github.com/LuxuriantTech/X288/blob/43c224c29780756061ff6a704ec687be9d065a23/hardware/m12-r2/rtl/bf16/m12_bf16_mac.v). Its SHA-256 with LF line endings is `104598741b0e308bd3920ad65ea32b4b9453cc149ab3cd1483b09636a410ddae`. The issue logic, integer arithmetic, local state, queue and verification in this directory belong to R3.

## Command and response interface

Assert `reset` for at least one rising edge before use. Reset synchronously clears all accumulators and discards every pipeline and queue entry. Both handshakes are disabled while reset is high. Payloads without a valid signal have no meaning.

A command transfers on an edge with both `cmd_valid` and `cmd_ready` high. The sender must hold the command constant until accepted or reset. It provides two-bit `cmd_op` and `cmd_id`, two 16-bit operands `cmd_a` and `cmd_b`, and `cmd_parity` equal to the reduction XOR of those 36 payload bits. The two-bit ID selects the accumulator. The four words start at zero and store raw bits. Load a suitable initial value when switching formats.

| Op | Input interpretation | Operation on the selected word C |
| --- | --- | --- |
| 0 LOAD | A is high, B is low | Store the concatenation of A and B |
| 1 BF16 | A and B are BF16, C is FP32 | Round A times B plus C once to FP32 |
| 2 DOT2 | A and B each pack two signed bytes | Add low-byte product and high-byte product to C, modulo 2^32 |
| 3 READ | A and B participate only in parity | Return C unchanged |

A response transfers on an edge with both `rsp_valid` and `rsp_ready` high. Each accepted command outside reset produces one in-order response unless reset flushes it. The core holds valid payloads stable through sink stalls. The two-bit `rsp_id` and `rsp_op` echo the received fields, even if those fields were corrupted. `rsp_data` is the 32-bit result or a zero error sentinel. `rsp_flags` is a five-bit status for this response alone.

| Flags (hex) | Meaning | State update |
| --- | --- | --- |
| 00 | Exact BF16 result or ordinary LOAD, DOT2 or READ | Write except for READ |
| 01 | Inexact FP32 normal, nearest with ties to even | Write |
| 03 | Exact nonzero magnitude below 2^-126 before rounding | Preserve C |
| 05 | Rounded exponent exceeds 127 | Preserve C |
| 08 | NaN, infinity or nonzero subnormal arithmetic input | Preserve C |
| 10 | Command parity failure, highest priority | Preserve C |

Either sign of zero is a valid BF16 or FP32 input. Exact floating zero returns positive zero. The design has bounded floating-point semantics with no gradual underflow or propagation of NaN payloads. Command parity catches any single flipped payload or parity bit. Even numbers of flips may escape. Accumulator storage, flow control and returned data have no error correction.

## Dependency and capacity rules

An issue at edge N blocks the same ID at N+1 through N+3. This conservative rule includes LOAD and READ. At N+4 the completing result can be forwarded to the next command with that ID, and the accumulator and response queue are updated. An unsuccessful operation leaves the old word available. The earliest response transfer is N+5. Local commit can therefore precede response consumption.

Four interleaved contexts can sustain one command per edge with a continuously ready sink. Each issue reserves a queue entry until consumption. Six reservations stall dispatch, even if the sink will free one at the current edge. This keeps `rsp_ready` off the combinational command-ready path. The arithmetic pipeline runs through stalls and can always complete previously accepted work.

## Reproduction

Run inside this directory with Python 3.10 or later. The first command only needs the standard library. Live simulation requires Icarus Verilog and vvp.

```sh
python -B -S audit.py
python -B -S audit.py --rtl
python -B -S audit.py --gate routed.v cells.v
```

The archive check regenerates the exact trace and the scheduler exploration and verifies [results.json](results.json), source hashes and expected mutation failures. The RTL command reruns the original and nine modified designs in a temporary directory. The gate command uses the two caller-supplied files in place of RTL and runs the same pin-level trace. Supply a mapped or routed netlist exporting `m12_core` and its matching functional cell models. Its result checks zero-delay behavior only. Timing, routing and the provenance of those files must be checked separately. For a manual replay use the following commands.

```sh
python -B -S audit.py --vectors vectors.txt
iverilog -g2012 -s tb -o sim cells.v routed.v tb.sv
vvp sim +VECTORS=vectors.txt
```

[oracle.py](oracle.py) computes fused expressions as exact fractions and uses Python's nearest-even integer rounding. Fourteen hand-derived examples check ties, cancellation, exponent boundaries, input faults, signed products and wraparound. The oracle updates architectural state in issue order and schedules responses by due cycle. [tb.sv](tb.sv) inspects only the module pins, checks ready and valid every cycle, and compares every valid payload, including blocked cycles.

The saved RTL run covers 17,867 cycles. It accepts 7,816 commands, flushes 65 by reset and checks 7,751 consumed responses. These comprise 3,098 BF16, 1,696 DOT2, 1,465 LOAD and 1,492 READ commands, including fault responses. The longest consecutive issue run is 256. The sink holds a response for up to 1,025 consecutive cycles. Directed fault cases flip each of the 37 protected positions individually. Temporary mutants disrupt forwarding, hazard detection, capacity, blocked response handling, parity, fault writes, signed multiplication, tie rounding and reset clearing. All nine diverge from the expected trace.

[scheduler.py](scheduler.py) independently enumerates the abstract control states from reset for a bubble or any of four requested IDs and either sink choice. It checks unique in-flight IDs, reservation conservation, ring layout, commit space and protection of a stalled head. There are 5,514 reachable abstract states and 55,140 non-reset transitions. With no new issues and a continuously ready sink, all outstanding work drains in at most six edges. Reset always returns to the initial state. The abstraction omits payloads and assumes the stated transition rules. It provides no formal equivalence proof for the RTL. These finite tests and control bounds establish neither application performance nor production silicon readiness.
