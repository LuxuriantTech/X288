# X288 | One-device architecture

**Decision.** Request a feasibility review of M12 with twelve 48 GB HBM4E stacks. Evaluate a separate HBM4 build at twelve 36 GB stacks if the faster memory cannot be secured. Keep M20 as a larger, separately laid-out development vehicle. Its 20 × 48 GB and conditional 20 × 64 GB options target 960 GB and 1,280 GB in one package. These are engineering targets. No part allocation or package approval is implied.

This is a compute GPU for AI. It has no display, rasterization, video or gaming requirement. The architecture defines one host-visible device, four compute dies and one local physical memory map. No other accelerator, host memory, storage device or compression multiplier contributes to the capacity. The host still provides drivers, commands and an initial copy of model data.

## What v2.5.0 changes

The [v2.5.0 evidence](https://github.com/LuxuriantTech/X288/tree/v2.5.0/release25) describes CUDA software on one RTX 4070 Ti. The six 8,192-token reviews ended at 48 generated tokens. Decode rate rose 13.20% and full-stream throughput rose 5.11%. The software kept an extra 272 MiB of restored weights and used one warp per normalization head, grouped attention and a direct key/value write. No change to a photomask, package, process or board followed from that run.

| Observation | Proposed architectural response | Test before accepting |
| --- | --- | --- |
| The first token still took 72.6% of mean request time at 8,192 input tokens. | Overlap matrix tile loads with arithmetic, support native reductions and fused normalization. | Trace cold and warm starts separately, then measure independent prompts through 131k tokens. |
| Grouped verification preferred different widths at different lengths. | Provide a programmable subgroup and multicast within a cluster. Keep width in the descriptor. | Compare logits, accepted IDs, time and joules by width against scalar execution. |
| Direct appends removed a staging copy. | Coalesce K16 and V8 stores at the L2 boundary, retaining scale and stop metadata. | Check exact cache bytes across partial tiles, eviction and preemption. |
| Restored weights trade memory for time. | Let software reserve immutable local pages and discard restored copies first under pressure. | Check locality, fragmentation, overlap with KV growth and memory use on each die. |
| Training speed also changed with validation and reload. | Add scatter/gather DMA, independent copy queues, reductions and checkpoint fences. | Include initialization, held-out scoring, optimizer state and verified reload in timing. |

None of these choices implies that the same percentage gains will carry to custom silicon.

## Proposed programming and execution model

1. **Boot and host boundary.** A PCIe Gen6 x16 endpoint target in quadrant Q0 enumerates one device. A management controller must check rail and thermal status, verify firmware, train the die links, test every stack, build a usable memory map and reject unqualified configurations. Other quadrants disable their host endpoint. No host PHY or link budget has been approved.
2. **Submission.** A driver creates per-process page tables, submission rings and completion queues. A proposed 64-byte dispatch record holds an opcode, context ID, kernel address, grid and group dimensions, pointers to arguments and a dependency fence. The command processor validates access and assigns groups to queues near their tensor shards. Long kernels yield at workgroup boundaries. Firmware must support reset isolation and watchdog recovery.
3. **SIMT.** Each cluster has eight cores. Each core has four warp schedulers, four 32-lane vector groups, a scoreboard, an active mask and a reconvergence stack. A warp contains 32 threads. The register file holds 65,536 FP32 words. Shared memory is 128 KiB per core. At 48 resident warps, the register limit would average 42 whole words per thread before block rounding. Occupancy also depends on shared memory, barriers and allocation granularity.
4. **Tensor compute.** Two matrix pipes per core each target a 16 × 16 × 4 BF16 inner product tile with FP32 accumulation. A slot count assumes both pipes issue every tick. It says nothing about a reachable issue interval. Inference uses packed W4 or W8 with block scales and optional W12 unpacking. Training prioritizes BF16, FP32 reductions and master weights. FP8 is an optional later mode requiring scaling and convergence checks. Include integer addressing, permute, exponent, reciprocal, reciprocal square root, random number generation and reduction operations.
5. **Storage.** Keep partial sums near the matrix operators. Double-buffer input panels in local SRAM. Each die has 64 distributed L2 slices, nominally 512 KiB per slice on M12 or 1 MiB on M20. Tag and controller storage, repair, ECC, TLBs, queues, instruction caches and firmware SRAM add area beyond the table. At a hypothetical 128 useful bytes per slice per tick and 1.8 GHz, the combined one-way read ceiling is 58.9824 TB/s. A fully cached M20 read path would already limit its 71.68 TB/s pin scenario. Study streaming bypass or a wider L2 before paying for more pins.
6. **Fabric.** Q0 and Q1 occupy the north row, Q2 and Q3 the south row. Each die has two nearest neighbors. Route X then Y. Separate request, response and collective traffic classes need independent credits and a deadlock analysis. The traffic model assigns 2 TB/s per direction per edge. A physical implementation needs a lane map, coding allowance, clocking, power, retry, training and BER tests. Link goodput remains an assumption.
7. **Memory semantics.** Private L1 caches have explicit clean and invalidate operations. A home L2 serializes atomics. Publish data at release and invalidate stale copies at acquire. Barriers inside a workgroup use local SRAM. Cross-die synchronization uses memory fences and completion records. A context switch must drain writes and handle TLB invalidations before reusing a context ID. Avoid transparent host paging in local capacity experiments.
8. **Training and scaling.** Assign attention heads, FFN shards, gradients and optimizer state to matching homes. Use on-package reductions for shared gradients and explicit peer collectives for multiple packages. Count communication in end-to-end time. Checkpoint via DMA into versioned buffers with all writes fenced before publishing a completion. No scale-out bandwidth is counted as local VRAM.
9. **Software deliverables required.** A native kernel ISA, assembler, simulator, LLVM or MLIR lowering, driver, runtime, math libraries and framework bindings remain open. The first operator set should include GEMM, attention, rotary embedding, RMSNorm, SwiGLU, softmax, cross entropy, backward passes, clipping and AdamW. The v2.5 CUDA binaries target NVIDIA hardware. They cannot be executed directly by this design.

### Resource targets for sizing

| Quantity | M12 | M20 |
| --- | ---: | ---: |
| Candidate process for the four compute dies | TSMC N2 | TSMC N2 |
| Reservation per compute die | 20 × 20 mm | 25 × 31 mm |
| Clusters per die | 8 | 12 |
| SIMT cores across four dies | 256 | 384 |
| Vector lanes across four dies | 32,768 | 49,152 |
| Matrix pipes | 512 | 768 |
| BF16 MAC slots per ideal tick | 524,288 | 786,432 |
| Register files / shared memory / L2, MiB | 64 / 32 / 128 | 96 / 48 / 256 |
| Local stack controllers per die | 3 | 5 |
| HBM data signals per die | 6,144 | 10,240 |
| HBM channels across the package | 384 | 640 |

These counts are design inputs to [the arithmetic model](../architecture.py). There is no technology-mapped netlist of these resources. For M12 the entire die including SRAM, routing, PHYs and non-core logic averages only 6.25 mm² per core. Obtain macro outlines and SRAM compiler results before confirming even the number of cores. Reduce cluster count before compromising the memory interface.

## Placement experiment

[Architecture results](architecture.json) test two assignments for the same 512 MiB read set. Four workers each read 64 pages of 2 MiB. A consecutive region per worker distributes 75% of each worker's bytes to other quadrants. Assigning frame number 4 × page + worker gives all workers local pages. Both assignments hit the same physical frames and the same aggregate stack histogram. Each period of the 256-byte stack rotation is counted analytically and checked at both ends using the mapper and its inverse.

In this constructed case, bytes summed over directed links fall from 512 MiB to zero. The 20-stack estimate changes from a 16 TB/s fabric limit to about 53.76 TB/s with 75% memory efficiency. This is a placement bound for independent private reads. Attention across shards, reductions, writes, synchronizations and shared tensors can force remote traffic. The model omits queueing and execution time. No measured speedup follows.

## Implementation boundary

The [SystemVerilog engine](../rtl/README.md) implements four signed 16-bit lanes, dot and saturated scaled subtraction. The [four-engine cluster](../system/README.md) connects actual descriptors to a single arbitration port and a behavioral memory testbench. Its memory envelope is an address space, not allocated physical HBM. The 41-bit mapper is shared conceptually with the proposed GPU. The prototype differs in arithmetic, width, port count, throughput and control. It does not implement the SIMT cores listed above.

Before using either binary capacity decoder on hardware, derive the trained byte count from vendor density, disabled channels, ECC, spares and reserved address ranges. The modeled GiB aperture deliberately exercises all decoder offsets. Only verified bytes may be exposed to a driver. The independent model-fit tables use decimal GB with an extra 10% held back.

