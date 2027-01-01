# R5 command and memory contract

The default top, [m12_dispatch](rtl/m12_dispatch.v), accepts two independent 80-bit streams. Parameters CORES = 8 or 4 and XOR_BANK = 0 or 1. Read the [dispatcher rules](rtl/README.md) for admission, retirement, barriers, slot lending, reset and the sticky per-stream fault flag.

All ports are synchronous to clk, positive edge, with active-high synchronous reset. All valid/ready transfers occur only outside reset. A stalled producer must keep valid and payload stable until accepted or reset. Reset flushes reservations, commands and unaccepted replies. A committed SRAM write survives reset. Reading a word before its first write is outside the contract.

## Storage

The [memory interface](memory/README.md) uses PORTS = CORES + 1. For the default top, ports 0–7 connect cores 0–7. Port 8 is the host. A 12-bit word address selects one of eight banks and one of 512 rows. The parity macro stores eight even-parity bits, one per nibble. A bad read returns an error. BIST and partial writes are disabled. The host can inspect and preload storage. Resident experiments exclude host traffic from timing. The [streamed experiment](stream/README.md) counts each host request, every reply and all computation. Unordered stores to the same address are not supported by the workload contract.

## Compute

Module m12_quad in rtl/m12_quad.v instantiates ONE R3 m12_core from rtl/m12_core.v and rtl/m12_bf16_mac.v, with four independent command lanes mapping to its four context IDs. Inputs clk, reset, [3:0] cmd_valid, [319:0] cmd_data, [3:0] done_ready. Outputs [3:0] cmd_ready, done_valid, [15:0] done_code. One standard storage port as above, master side (outputs req_valid, req_write, [11:0] req_addr, [31:0] req_wdata, rsp_ready, inputs req_ready, rsp_valid, rsp_error, [31:0] rsp_rdata). No other mandatory ports. Each lane holds at most one descriptor through completion. m12_cluster wraps eight quads by default and one m12_sram. Lane 4*c+i uses context i of core c. Valid commands to different lanes can complete in any order. The caller must sequence dependencies across descriptors and avoid unordered writes to the same word.

One unsigned 80-bit descriptor per lane, with lane zero in the low bits.

| Bits | Field |
| --- | --- |
| 11:0 | A word address |
| 23:12 | B word address |
| 35:24 | D destination and optional seed |
| 47:36 | G gate word address |
| 55:48 | Number of terms, 1 through 255 |
| 63:56 | A stride in words, 0 broadcasts |
| 71:64 | B stride in words |
| 79:72 | Flags |

Flags are bit 0 DOT2, bit 1 seed from D, bit 2 negate A, bit 3 ReLU, bit 4 gate by G positive. Bits 7:5 reserved zero. DOT2 permits only flags 1 or 3. No wrapping addresses. Check n, flags and overflow, refuse invalid descriptors with no writes. Per term, read A and B at base plus index times stride. In BF16 mode round each FP32 operand to BF16 nearest ties even before arithmetic. Negating A flips its BF16 sign. Accumulate in FP32 using R3 fused multiply-add order from the original D word if seeded or zero. After accumulation, ReLU clamps negatives and signed zeros to +0, then an optional gate produces +0 unless the FP32 word G is strictly positive. Inputs, seeds and gates in floating mode must be finite normals or either zero. Unsupported floats or a nonfinite rounded operand fail. In DOT2 mode use the low 16 bits of each word as two signed bytes, summing both products into a wrapping 32-bit accumulator. Write one 32-bit result to D and wait for its acknowledgement. Completion codes are 0 success (including inexact), 1 invalid descriptor, 2 arithmetic or unsupported numeric input, 3 memory parity or response error. Faults before a store must suppress that store.

## Direct cluster

The [cluster](rtl/m12_cluster.v) exposes 4 × CORES lanes, with lane zero in the least significant bits. Each lane uses one valid, ready and completion handshake, 80 payload bits and a four-bit result code. The dispatch wrapper tracks the assignment of accepted commands to lanes. The training range 0–2047 and inference range 2048–4095 are software conventions for concurrent runs. A standalone stream may use the full address space. No hardware protection, host DMA, PCIe controller, HBM path or instruction processor is implied.
