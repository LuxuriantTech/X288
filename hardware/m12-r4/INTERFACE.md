# R4 experimental interface

All ports are synchronous to clk, positive edge, with active-high synchronous reset. All valid/ready transfers occur only outside reset. A stalled producer must keep valid and payload stable until accepted or reset. Reset flushes reservations, commands and unaccepted replies. A committed SRAM write survives reset. Reading a word before its first write is outside the contract.

## Storage

Module m12_sram in rtl/m12_sram.v, fixed five ports, four banks, 1,024 rows per bank. Port i occupies the low-first slice starting at i times the field width. Inputs clk, reset, [4:0] req_valid, req_write, [59:0] req_addr, [159:0] req_wdata, [4:0] rsp_ready. Outputs [4:0] req_ready, rsp_valid, rsp_error, [159:0] rsp_rdata. Word addresses 0..4095. Low two bits select bank by default. Parameter XOR_BANK=0. When 1, XOR the low two bits with address bits 3:2 before bank selection. Row is always address[11:2]. One transfer per bank per cycle, rotating arbitration. At most one outstanding response per port, replacement on the same edge as pop permitted. Store commits at request acceptance. Write replies return zero. Read replies carry data and parity error indication. Each stored word carries even parity. No request parity. Port 4 is for host initialization and inspection. Ports 0..3 serve the cores.

## Compute

Module m12_quad in rtl/m12_quad.v instantiates ONE R3 m12_core from rtl/m12_core.v and rtl/m12_bf16_mac.v, with four independent command lanes mapping to its four context IDs. Inputs clk, reset, [3:0] cmd_valid, [319:0] cmd_data, [3:0] done_ready. Outputs [3:0] cmd_ready, done_valid, [15:0] done_code. One standard storage port as above, master side (outputs req_valid, req_write, [11:0] req_addr, [31:0] req_wdata, rsp_ready, inputs req_ready, rsp_valid, rsp_error, [31:0] rsp_rdata). No other mandatory ports. Each lane holds at most one descriptor through completion. m12_cluster wraps four quads and one m12_sram. Lane 4*c+i uses context i of core c. Valid commands to different lanes can complete in any order. The caller must sequence dependencies across descriptors and avoid unordered writes to the same word.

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

## Top level

Module m12_cluster in rtl/m12_cluster.v, parameter XOR_BANK=0, inputs clk, reset, [15:0] cmd_valid, [1279:0] cmd_data, [15:0] done_ready, outputs [15:0] cmd_ready, done_valid, [63:0] done_code. Host inputs host_req_valid, host_req_write, [11:0] host_req_addr, [31:0] host_req_wdata, host_rsp_ready. Host outputs host_req_ready, host_rsp_valid, host_rsp_error, [31:0] host_rsp_rdata. Internal fabric wires named req_valid, req_write, req_addr, req_wdata, req_ready, rsp_valid, rsp_ready, rsp_error, rsp_rdata as defined above. The host bench only loads and reads outside active computation. No instruction processor, DMA or HBM is assumed.
