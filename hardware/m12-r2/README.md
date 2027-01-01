# X288 M12 R2 | A 576 GB compute package study

[Engineering report](X288-M12-R2-EN.pdf) · [Interactive explorer](Explore-M12-R2.html) · [Package STEP](mechanical/M12-R2-package.step) · [Q2 abstract GDS](plan/M12-Q2-plan.gds) · [Physical design evidence](physical/README.md)

**Decision: continue research and hold manufacturing.** The full 22 × 20 mm compute die has a geometric plan. Three much smaller circuits have standard-cell implementations on the academic GT2N platform. A qualified TSMC N2 implementation of the complete GPU is still missing. Do not manufacture, connect or energize the carrier.

## What changed

| Item | M12 R1 | M12 R2 |
| --- | ---: | ---: |
| Die footprint | 20 × 20 mm | 22 × 20 mm |
| Die inventory | 4 × 64 proposed cores | 4 × 64 proposed cores |
| Shared HBM edge reserve with movable centers | 0 mm | 2 mm |
| Interposer | 70 × 70 mm | 74 × 70 mm |
| Substrate | 100 × 100 mm | 100 × 100 mm |
| Nominal local capacity | 12 × 48 GB | 12 × 48 GB |
| Furthest center-to-center Manhattan distance to HBM | 11.9 mm | 10.2 mm |

![Compute die plan with its three HBM interfaces](die/floorplan.svg)

The extra 2 mm is shared across the paired edge. Its fixed PHY centers allow 9.6 mm each. H2 shares a side with host I/O and boot logic. All three 9 mm interfaces could therefore grow to **9.4 mm each** without relocating their centers. With recentering, H2 limits the common width to 9.7 mm before any extra hard-IP keep-out. [Area, component and package sensitivities](die/README.md) include the 21 mm alternative. Extra silicon and interposer area may increase cost.

[Samsung's 48 GB HBM4E sample](https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples) motivates the 576 GB target. It is an assumption, in decimal bytes. Four groups of three stacks give 144 GB per chiplet. No production memory has been acquired, tested or reserved. The [example PHY](https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html) and the memory sample have no established compatibility with X288.

## Read the evidence by scale

1. **Module.** The [escape study](escape/README.md) assigns 30,720 proposed planar signals on four layers. Eighteen columns of remapping leave 310 µm on the tight edge. The [mechanical model](mechanical/README.md) replaces eight thermal contacts that would leave 256 mm² uncovered. The STEP is the updated package only. The [earlier carrier](https://github.com/LuxuriantTech/X288/tree/m12-r1/hardware/m12/board) remains a provisional, unpowered R1 design.
2. **Full outline.** The [Q2 stream](plan/README.md) places 12,160 proposed SRAM banks, 131,072 BF16 outlines and 127 interconnect windows. A regular array fits with 0.936 µm of spacing per side. Increasing that allowance to 1 µm leaves each matrix region 19 slots short. It represents the striped [network experiment](noc/README.md). Synthetic inference traffic takes 627 ticks instead of 651. Training traffic takes 1,542 instead of 1,622. The gradient exchange alone gets worse. No X288 silicon performance follows from those figures.
3. **Executable subset.** The [INT8 vehicle](rtl/README.md) exercises 64 tiny compute engines, three memory groups, faults and backpressure. A [separate four-stage BF16 lane](rtl/bf16/README.md) checks 45,736 reference outputs and flags. The [four-stream feedback circuit](rtl/feedback/README.md) passes 6,656 more checks. It accepts a new operation each cycle when four independent sums alternate. None of the three circuits contains the full proposed SIMT core, its 2,048 BF16 MAC slots or actual HBM.
4. **Routed cells.** The [physical directory](physical/README.md) preserves the failed 1 ns chiplet trial, the slower repair, two BF16 layouts and the routing warnings. After the 3.5 ns repair the router still flags **6,638 violations**. The extracted slacks are diagnostic only. This layout cannot be accepted. The global estimate passed timing, but extraction from the detailed route identified 6 hold failures. The clock rates are analysis constraints. They are unsuitable for projecting tokens per second or training time.

## Reproduce

From this directory, the first command verifies the archive, regenerates the analytical studies, runs negative tests and checks routed placement, timing and gate evidence. It requires Python 3.11 or newer and no external network. The other commands add live tests.

~~~sh
python -B -S audit.py
python -B audit.py --rtl
python -B audit.py --synth --geometry
~~~

Use Icarus Verilog 12 or 13 with vvp for simulation. The generic synthesis comparison uses Yosys 0.72. The geometry replay needs KLayout Python 0.30.14 and cadquery-ocp-novtk 7.9.3.1.1. See [the Linux physical flow](physical/README.md) for the separate GT2N synthesis, placement and routing toolchain. GitHub CI verifies saved physical evidence and reruns the functional Verilog tests. It does not rebuild OpenROAD layouts.

Open the HTML locally to select a stack, vary PHY widths and clearances, move interface centers, change cell delays or locate unresolved routing markers. Rebuild with `python -B viewer.py`. Use `python -B report.py` with ReportLab 4.4.10 for the English monochrome report. Regenerate on a copy so the original study manifest remains available.

## Release boundary

The next stage requires real SRAM and PHY abstracts, verified pin assignments, integrated control and compute RTL, full clock and power distribution, multi-corner timing, electrical qualification, independent DRC and LVS, and updated package-to-board verification. R2 provides no data supporting an efficiency, cost or performance lead over a commercial GPU.

[File checksums](SHA256SUMS) · [License](LICENSE) · [Notices](NOTICE) · [R1 evidence](https://github.com/LuxuriantTech/X288/releases/tag/m12-r1) · [Independent software release](https://github.com/LuxuriantTech/X288/releases/tag/v2.5.0)
