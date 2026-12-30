# X288 hardware studies

The CUDA measurements use a GeForce GPU. The modules below were tested separately. None was integrated into that GPU or a fabricated X288.

| Component | Available evidence | What remains |
|---|---|---|
| [Commit controller](../rtl/x288_commit.sv) | [8,604 Icarus comparisons](../results/commit.json) and generic Yosys synthesis | Registered interface, timing closure, integration with the cache and scheduler |
| [W12 reader](../rtl/x288_w12.sv) | [4,096 codes, nine tag faults and 282 sampled tiles](../results/rtl.json) | Controller, physical memory interface, timing constraints and power measurements |
| [Exploratory blocks](blocks/README.md) | 46 SystemVerilog files, one header and 58 selected elaborations | Functional verification, full dimensions and system integration |
| [P06 carrier](p06/README.md) | [31-page design reference](p06/X288-Engineering-Reference-EN.pdf), [editable schematic](p06/X288.kicad_sch), [board layout](p06/X288.kicad_pcb) and [earlier checks](p06/active-checks.json) | Approved component and package data, power-path design, mechanical review, cooling, signal integrity and laboratory tests |

## Read the board status before opening the design

**Do not manufacture, connect or energize P06.** The connector candidate has a different contact count, the regulator conflicts with the height allocation and the input protection is unresolved. The 48 V entry, PCIe channel and high-bandwidth memory interface have no hardware qualification. The schematic uses conceptual functions for unavailable silicon. The existing electrical and layout checks only verify consistency against that model.

Use [the P06 instructions](p06/README.md) in a disposable copy if running the KiCad checks. The archived design has its own checksum manifest. It predates the new verifier. No foundry, process node, rack cost or performance has been established by the CAD files.

## Logic boundaries

The new combinational controller compares seven 18-bit proposals with eight target predictions. Output is a contiguous valid mask, count and selected tokens. On the first mismatch it includes the target's replacement. Widths 1, 2, 4 and 8 are supported. The 4-bit remaining count is saturated at 15 before it enters the block. The testbench exhausts 128 match patterns for each legal width and positive horizon, rejects 196 malformed control combinations and replays 728 reconstructed blocks from the first measurement process.

The controller consumes the target outputs supplied to it. It cannot verify the model or the cache. The test uses recorded emitted tokens and independently reconstructed proposals, with poison values in unobservable positions. It does not claim that every rejected logit was captured from the GPU. The [software replay](../replay.py) and [RTL checks](../rtl/check_commit.py) document this boundary.
