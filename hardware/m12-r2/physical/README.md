# GT2N standard-cell experiments

[Timing and placement data](results.json) · [Area and routing attempts](iterations.txt) · [Independent audit](check.py) · [Rebuild the flow](replay.py)

These trials target the **GT2N academic 2 nm library** published by Jang and colleagues at Georgia Tech. [GT2N at the recorded revision](https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a) contains 72 cells in the selected W31 LVT view. Its numbers cannot validate TSMC N2 or a supplier-specific SRAM or HBM implementation. The full die is represented by the [abstract plan](../plan/README.md).

## Evidence from four layouts

All figures below use one typical 0.7 V, 25 °C library. Positive slack indicates that the stated timing constraint was met in the analysis. Clock periods are design inputs.

| Circuit | Period | Placed cells | Estimated setup / hold, ps | Extracted setup / hold, ps |
| --- | ---: | ---: | ---: | ---: |
| [BF16 lane](lane/) | 1 ns | 3,008 | +37.36 / +1.81 | +38.913 / +1.131 |
| [BF16 with feedback](feedback/) | 1 ns | 3,835 | +39.29 / +7.97 | +42.175 / +5.352 |
| [64-engine INT8](chiplet/) | 1 ns | 140,252 | −2,196.15 / −213.05 | −2,320.667 / −214.982 |
| [Revised INT8](corrected/) | 3.5 ns | 152,945 | +412.81 / +5.08 | +242.383 / -6.382 |

The first INT8 implementation has no slack for a 1 GHz clock. Its worst setup path ends at `req_parity[0]`. The memory return path from `rsp_rdata[189]` has the worst hold slack. Slowing the clock helps setup. It cannot solve early transitions on its own.

The 3.5 ns trial changes the period to about 285.7 MHz while retaining the external input window of 40 to 150 ps, output constraints of −20 and 150 ps, 20 ps input transition, 2 fF output load, 45 ps setup uncertainty and 15 ps hold uncertainty. The main clock remains propagated through the placed clock tree. Input buffering and a smaller hold repair target reduced congestion. The new implementation has 12,693 additional cells, including 198 input buffers and 12,455 plus 40 hold buffers. The register count remains 7,536 and the transaction protocol is unchanged. The final row is a timing study of a small accelerator circuit, never an operating speed for the planned 64 full SIMT cores.

After the 3.5 ns repair the router still flags **6,638 violations**. The extracted slacks are diagnostic only. This layout cannot be accepted. The global estimate passed timing, but extraction from the detailed route identified 6 hold failures. The [final markers](corrected/route.drc) remain in the archive. Completing signal geometry does not resolve shorts or spacing errors. Treat the independent count in [results.json](results.json) as a blocker even if global routing shows no overflow.

Of those markers, 3,166 involve end-of-line keep-outs, 1,649 involve corner spacing, 1,281 are short markers, 488 are metal spacing, 44 are cut shorts, eight are rectangle constraints and two are cut spacing. M2 and M3 account for 4,863 of 6,638 markers. The [offline explorer](../Explore-M12-R2.html) maps the marker centers into 64 × 64 bins. Multiple markers can refer to related geometry. They do not count independent physical defects.

All marker boxes lie in the same 20.024 × 10.444 µm rectangle from (36.335, 106.412) to (56.359, 116.856) µm. This is 1.47% of the test layout. Counting instance origins in that window before and after repair gives 2,482 and 8,538 respectively. The number of origins with names beginning with `hold` increases from 135 to 6,183. That identifies a candidate for a controlled spacing experiment. It does not isolate a cause or represent occupied cell area.

The next layout trial should separate crowded hold repairs from the memory request path, redistribute the new buffers and recheck lower-metal access before adjusting the clock again. The functional simulation uses the intended netlist, so it cannot detect physical shorts in the detailed wiring.

### Cell-delay sensitivity

[stress.tcl](stress.tcl) applies 0.99×/1.01×, 0.97×/1.03× and 0.95×/1.05× early/late factors to cell delay after extraction. Interconnect and external constraints are unchanged. These factors are hypothetical. They cannot establish variation margins or yield. The BF16 hold margin falls below zero in the ±3% experiment. Setup fails as well at ±5%.

| Extracted setup / hold, ps | ±1% | ±3% | ±5% |
| --- | ---: | ---: | ---: |
| [BF16 lane](lane/stress.txt) | +30.603 / +0.441 | +13.984 / −0.937 | −2.634 / −2.316 |
| [BF16 with feedback](feedback/stress.txt) | +34.303 / +4.991 | +18.448 / +4.268 | +2.026 / +3.333 |
| [INT8 initial](chiplet/stress.txt) | −2,333.650 / −216.892 | −2,359.617 / −220.713 | −2,385.583 / −224.534 |
| [INT8 revised](corrected/stress.txt) | +229.882 / -6.823 | +204.876 / -7.704 | +179.871 / -8.585 |

### Negative and intermediate evidence

- The quick ABC mapping occupied 5,934.15 µm² before physical changes. The selected area mapping of the same top occupied 4,316.21 µm². No reduction in the fabricated cost of the chiplet follows from this comparison. Both initial layouts failed the 1 ns constraint.
- The initial 32% BF16 trial missed setup. A later 38% target with a 20 ps hold margin reached the buffer cap. A 35% trial with 80 ps setup and 10 ps hold repair targets cleared timing at the recorded corner. Its routed DEF and extracted slacks reproduced in a separate build from a fresh platform download.
- [hold.tcl](hold.tcl) applies a 25 ps target to the slower INT8 case. Adding 24,825 hold buffers produced global overflow of 411. [spread.tcl](spread.tcl) reduced this to 155 but left an unroutable global solution. In [ports.tcl](ports.tcl), input buffering and a 10 ps target eliminated global overflow. Hold still missed by 20.40 ps. [finish.tcl](finish.tcl) addressed remaining early paths. Both the placement strategy and margin changed, so the improvement cannot be attributed to one change.
- The independent functional checks derive logic models from Liberty, then run Icarus on the cell netlists. The two INT8 layouts reproduce all 12 reference scenarios. The BF16 lane matches all 45,736 results and flags. A [feedback wrapper](../rtl/feedback/README.md) adds four FP32 sums and passes 6,656 further comparisons. Its 45% initial utilization, 1 µm core border and second hold pass give a compact outline. The larger variant is unsuitable for the proposed slot spacing. These zero-delay simulations do not prove equivalence for all input sequences.

## How to read each trial

* `routed.def.gz` is the signal layout. The [cell dimensions](cells.json) are in DEF database units, 2,000 per µm. The Python check reads the DEF, checks each occupied row of every cell including double-height flip-flops, and checks for overlaps, orientation, site alignment and missing routed nets. The density maps count origins per bin. An unused one-terminal signal needs no connection.
* `extract.txt` preserves selected synthesis and router messages, including skipped rules. `classes.txt` compares path classes after reopening the global-routing database. `paths.rpt` and `constraints.sdc` preserve the initial timing calculation. Minor differences on reload can occur due to numerical precision and re-estimation.
* `extraction.txt` and `extracted.rpt` refer to the **detailed** route. [OpenRCX](https://openroad.readthedocs.io/en/latest/main/src/rcx/README.html) uses the matched 21-metal RC deck. The signal implementation used the 15-metal frontside view. [extract.tcl](extract.tcl) reads the original wire geometry, adds the six missing clock-rule records on unused backside layers in a scratch DEF, then computes and reads back SPEF. No routed segment uses those six layers. Couplings below 0.1 fF are grounded. Unannotated drivers are checked against unused outputs or unloaded clock-tree dummy outputs. No partially annotated drivers are accepted.
* `route.drc` contains the final list of router markers. An empty file means no remaining markers for implemented rules. The tool reports **DRT-0349** on V1 through V8. It skips LEF58 enclosure entries without CUTCLASS. No independent foundry DRC, LVS, metal fill, antenna, noise or multi-corner qualification is implied.
* VDD and VSS are logical global connections. There is no routed power grid, backside supply implementation, IR-drop result, validated clock source, package I/O timing contract, compiled SRAM or actual HBM PHY. STA-1171 reports zero default fanout load. Activity-limit warnings prevent a power claim. Keep the 1 ns failure and the narrow margins visible when comparing alternatives.

## Rebuild on Linux

The recorded toolchain was Ubuntu 24.04 x86-64, Python 3.12, distro Yosys 0.33 (2584903a060) with yosys-abc, Icarus Verilog 12.0, and [OpenROAD 26Q4-5229-g4460b8d2ae](https://github.com/The-OpenROAD-Project/OpenROAD/releases/tag/26Q4-5229-g4460b8d2ae), two threads. The official OpenROAD Linux archive SHA-256 was `a20819df2b352e250c42b5aa1cab2b82e549b64a469291f17dc2911f5f039852`. This is a separate flow from the tool-independent RTL oracle and generic Yosys checks.

Run from this directory. Keep output folders outside the archived source. The first command checks the supplied evidence with the standard library. The second explicitly downloads the pinned GT2N example archive, verifies its digest and extracts only seven named platform files to a new folder. Omit `--fetch` with an existing matching platform.

~~~sh
python3 -B -S check.py
python3 -B -S replay.py --platform /path/to/gt2n --fetch
python3 -B -S replay.py --platform /path/to/gt2n --run lane --extract-only --out /scratch/rc-only
python3 -B -S replay.py --platform /path/to/gt2n --run lane --out /scratch/new-lane
python3 -B -S replay.py --platform /path/to/gt2n --run feedback --out /scratch/new-feedback
python3 -B -S replay.py --platform /path/to/gt2n --run chiplet --out /scratch/new-chiplet
python3 -B -S replay.py --platform /path/to/gt2n --run corrected --out /scratch/new-repair
~~~

Use `--extract-only` for any of the four targets to recompute the detailed timing from the archived DEF, SDC and pinned libraries. It checks both slacks, failing path counts, driver coverage and the cell-delay sensitivity sweep. This shortcut needs OpenROAD and the platform files. It skips simulation and synthesis.

The corrected flow starts at the same clock-tree checkpoint as the first trial. It rebuilds the baseline, reloads that checkpoint, applies input and hold corrections and routes the new design. The two failed global-routing experiments are optional diagnostics outside that automated sequence. The executable checks the functional output. Compare the new routing, DRC and timing reports explicitly because placer and router versions can change the exact geometry.

[GT2N project terms](GT2N-LICENSE.txt) · [Cell attribution](GT2N-CELLS.txt) · [Project scope](../NOTICE)
