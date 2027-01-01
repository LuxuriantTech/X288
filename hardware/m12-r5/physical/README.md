# R5 physical study | IHP SG13G2 at 130 nm

[Aligned top GDS](aligned/M12-R5-aligned.gds.gz) · [Routed DEF](aligned/routed.def.gz) · [Cell netlist](aligned/routed.v.gz) · [Memory-only GDS](memory/M12-R5-memory.gds.gz) · [Checks and metrics](results.json) · [Pinned inputs](sources.json)

R5 integrates 16 hard macros with standard-cell logic on an open process. The [IHP SG13G2 kit](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26) supplies GDS, LEF and Liberty views. The [platform inputs](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/81d3e8f335dfeac866a6e60726a3b3be13dd0e12/flow/platforms/ihp-sg13g2) supply the stream map, tracks and RC rules. The two GDS files include the physical standard-cell and memory masters. They are study layouts. The open kit, this design and this verification do not constitute production signoff.

## Three implementation runs

| Implementation | Die box (mm) | Components | Router length (m) | Signal vias | Off-track warnings | Final markers |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory | 2.04 × 1.10 | 13,127 | 2.1334 | 119,192 | 466 | 0 |
| Initial | 2.92 × 2.80 | 131,884 | 8.2931 | 916,906 | 121 | 0 |
| Aligned | 2.92 × 2.80 | 131,302 | 8.3027 | 911,268 | 0 | 0 |

- **Memory** contains the nine-client arbiter, error checks and 16 single-port macro instances. It isolates the memory and supply routing. Its smaller die box and initial pin grid are specific to this control.
- **Initial** adds the two-stream dispatcher and all eight mixed cores with low-bit addressing. The Yosys standard-cell area estimate omits hard macro area. Die dimensions include placement whitespace, power distribution and routing channels.
- **Aligned** shifts the four mirrored parity macros upward by 0.20 µm so their signal pins span the Metal2 track at y = 165.48 µm. The two assemblies also differ in buffer insertion. The [placement](place.tcl) and [incremental repair](refine.tcl) retain global estimates and the remaining physical violations separately. These changes do not isolate the effect of any single fix.

The Yosys build imports the SRAM interfaces as library cells. It maps the surrounding logic to SG13G2. The two full designs start with identical mapped logic. For each design the exported detailed-route Verilog hashes to the same bytes as that design's global-route Verilog. The functional replay uses Liberty-derived cell functions and the three [IHP simulation files](../memory/models/provenance.json). Each run finishes the concurrent programs in 39,592 cycles and matches all 1,099 public readbacks. No wire or cell delays enter those functional simulations.

[signals.py](signals.py) compares every macro bit in routed Verilog and DEF. It checks all 2,048 signal endpoints, including 336 high straps for delay and write masks and 864 low straps for disabled BIST. Each of the remaining 848 endpoints must also match its routed signal. [Negative controls](test_signals.py) swap two data bits and force a BIST enable. This cross-check verifies the named connections in both representations. It cannot replace extraction of the complete GDS netlist.

## Power distribution and SRAM checks

[power.tcl](power.tcl) joins VDD! and VDDARRAY! to a common 1.20 V domain and VSS! to ground. Metal1 feeds the cell rows. A 5 µm ring surrounds the core. TopMetal1 and TopMetal2 straps are 2.2 µm wide at 75.6 µm pitch. Metal5 crosses the arrays with 1.6 µm stripes at 21.84 µm pitch. Each data or parity macro receives power through its own Metal4 rectangles.

1. [rails.py](rails.py) compares the Metal4 GDS polygons in the two source macros with the LEF terminals. Their geometric differences have zero area. It applies the placement transforms, verifies the explicit rail assignments and checks all 6,784 arrays of 18 Via4 cuts against the strips and stripes. The four [negative tests](test_contacts.py) exercise broken contacts and rail associations.
2. [probe.py](probe.py) reads the merged GDS independently. It uses [KLayout connectivity extraction](https://www.klayout.de/doc-qt5/code/class_LayoutToNetlist.html) on Metal4, Via4, Metal5, TopVia1, TopMetal1, TopVia2 and TopMetal2. It requires separate nets at both sets of upper rail labels, then probes the transformed center of each Metal4 strip. All **448 VDD!, 384 VDDARRAY! and 448 VSS!** probes reach the expected rail in both layouts. [test_probe.py](test_probe.py) inserts a short and removes the upper connections on private copies. Both changes must fail. The probe does not extract transistors, lower metal or a full LVS netlist.
3. [PDNSim](https://openroad.readthedocs.io/en/latest/main/src/psm/README.html) checks the two grids and estimates static voltage loss. The [script](ir.tcl) uses per-layer sheet resistance and via values, idealized 80 µm bump sources at 260 µm pitch with interval two and no package impedance. The first automatic activity propagation [did not converge](aligned/nonconverged.log). Retained comparisons fix global logic activity at 0.10 transitions per clock, duty 0.5. Macro power is assigned as 5 mW per data array and 2 mW per parity array, then both are tripled. The two experiments stress the grid under assumed loads.

| Layout | Macro loads | Modeled total (mW) | Worst VDD drop (mV) | Worst VSS rise (mV) |
| --- | ---: | ---: | ---: | ---: |
| Initial extracted | 1× | 88.7 | 0.366 | 0.322 |
| Initial extracted | 3× | 201.0 | 1.098 | 0.966 |
| Aligned global | 1× | 84.5 | 0.560 | 0.322 |
| Aligned global | 3× | 197.0 | 1.098 | 0.966 |
| Aligned extracted | 1× | 88.6 | 0.672 | 0.322 |
| Aligned extracted | 3× | 201.0 | 1.098 | 0.966 |

Rows labeled extracted read the final routed DEF and nominal SPEF. Global values come from the aligned design before detailed routing. VDD and VSS extrema may occur at different instances. The voltage files include standard cells and each distinct macro terminal. The offline audit recomputes extrema from those files, so they can differ slightly from rounded log values. No row measures chip power, transient droop, inrush, energy per operation, electromigration or regulator efficiency.

## Timing and electrical limits

A 40 ns clock, 0.45 ns setup uncertainty and 0.08 ns hold uncertainty apply to the routed design with a propagated clock tree. Input delay bounds are 0.4 to 2 ns. Output delay bounds are −0.15 to 2 ns. Output load is 0.025 in the library capacitance unit. See [floor.tcl](floor.tcl) and [the final constraints](aligned/final.sdc).

[The timing script](corners.tcl) imports the routed DEF through [reload.tcl](reload.tcl) and extracts one nominal network using OpenRCX. This canonical import avoids small rounding differences from reusing an in-memory routing database. The same SPEF serves all three library cases. Typical is 1.20 V at 25 °C. Slow is 1.08 V at 125 °C. Fast is 1.32 V with logic at −40 °C and SRAM at −55 °C, a mixed-temperature sensitivity case. No extra RC corners or on-chip variation derates apply.

| Run | Library | Setup slack (ns) | Hold slack (ns) | Setup / hold failures | Slew | Fanout | Capacitance |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Memory | typ | +23.69374 | +0.20891 | 0 / 0 | 33 | 1 | 139 |
| Memory | slow | +14.93140 | +0.37856 | 0 / 0 | 245 | 1 | 137 |
| Memory | fast | +28.52698 | +0.11348 | 0 / 0 | 3 | 1 | 143 |
| Initial | typ | +15.09072 | +0.09030 | 0 / 0 | 8 | 17 | 70 |
| Initial | slow | +1.24174 | +0.19591 | 0 / 0 | 229 | 17 | 69 |
| Initial | fast | +22.39209 | +0.02712 | 0 / 0 | 0 | 17 | 71 |
| Aligned | typ | +14.02596 | +0.08790 | 0 / 0 | 0 | 0 | 0 |
| Aligned | slow | -0.42645 | +0.19098 | 12 / 0 | 397 | 0 | 0 |
| Aligned | fast | +22.05261 | +0.02717 | 0 / 0 | 0 | 0 | 0 |

Slew, fanout and capacitance columns count report entries. More than one check can apply to a pin. Positive worst slack alone cannot qualify this design. All unannotated drivers map to dummy clock-load instances with no output connection in the corresponding routed netlist. No driver is partly annotated. Separate SRAM reports select all 320 output pins and retain the worst minimum and maximum paths through that group.

The initial global route reports 83 electrical entries. The aligned one starts at 58 and the [incremental repair](aligned/refine.log) clears those entries. Extracting the final geometry changes the result. At the typical corner, the initial design has **95** entries and the aligned design has **0**. The slow library gives **397** on the aligned design. See the [typical](aligned/rules-routed-typ.rpt), [slow](aligned/rules-routed-slow.rpt) and [fast](aligned/rules-routed-fast.rpt) rule reports. Manufacturing remains blocked.

The trade-off appears at the slow corner. The initial route passes setup with +1.242 ns. In the aligned layout, all [12 failing paths](aligned/slow-failures.rpt) start at synchronous reset. The worst slack is −0.42645 ns. The fast and nominal corners each pass setup and hold with zero electrical entries. The slow corner has 397 transition-time violations, more than the initial design's 229. None of the reset paths is marked false.

[The 41 ns sensitivity check](sensitivity.tcl) changes only the period in the [SDC](aligned/sensitivity.sdc). All three cases then pass setup and hold. Slow setup reaches +0.57355 ns. The 397 [slow transitions](aligned/rules41-slow.rpt) remain. A longer cycle cannot repair edge rates. The next physical revision needs to repair the synchronous reset path and buffer or resize the offending nets under the slow library, then rerun the complete checks. The archived replay repeats both the original failure and the sensitivity run.

The router skipped LEF58 enclosure cases lacking CUTCLASS (DRT-0349). Its supported marker count is not an independent foundry DRC. This project also lacks full LVS, antenna and density closure, manufacturing fill, production test coverage, pads, packaging, dynamic supply and thermal verification. The results cannot be scaled to another process by a feature-size ratio.

## Reproduction on Linux

The archive audit and its geometry checks require only Python 3.11 or newer. To regenerate the physical study, use Yosys 0.33, OpenROAD 26Q4-5229-g4460b8d2ae and the platform subset in [sources.json](sources.json). The flow uses two OpenROAD threads. Versions and routing order can change hashes. Extraction starts from the included DEF, so it avoids rerunning the detailed router. Cell replay requires Icarus and vvp.

Run from the R5 root. Each output directory must be new. Only the explicit fetch step downloads the 22 pinned inputs. You can point KIT at a matching local directory and omit that step.

```sh
work=$(mktemp -d)
export KIT="$work/platform"
python3 -B -S physical/replay.py --platform "$KIT" --fetch
python3 -B -S physical/replay.py --platform "$KIT" --run aligned --stage synth --out "$work/synth"
python3 -B -S physical/replay.py --platform "$KIT" --run aligned --stage gate --out "$work/gate"
python3 -B -S physical/replay.py --platform "$KIT" --run aligned --stage grid --out "$work/grid"
python3 -B -S physical/replay.py --platform "$KIT" --run aligned --stage extract --out "$work/extract"
python3 -B -S physical/replay.py --platform "$KIT" --run aligned --stage full --out "$work/full"
```

Select one or more independent stages. The grid stage covers synthesis, placement and global routing. The aligned grid also checks the incremental correction and global voltage tables. The extract stage compares timing and, for the complete blocks, the four post-route voltage tables. The full stage rebuilds the implementation through detailed routing and then runs extraction. Substitute `memory` or `initial` for the two control layouts. The gate stage needs a full compute top.

For layout checks, install the KLayout Python module 0.30.14. These commands do not start an editor. The probe compares both connectivity and the uncompressed stream digest. Its two fault tests use temporary copies of the smaller layout.

```sh
python3 -B physical/rails.py "$KIT" physical/aligned/routed.def.gz "$work"
cmp physical/landing.json "$work/landing.json"
cmp physical/connections.json "$work/connections.json"
python3 -B physical/layout.py "$KIT" physical/aligned/routed.def.gz "$work/design.gds"
python3 -B physical/probe.py "$work/design.gds" physical/aligned/probe.json
python3 -B physical/test_probe.py
```

The scripts disable stream timestamps. The released archive stores both the Verilog and DEF in gzip form. The compact audit checks the digests, SRAM cell references, power terminals, timing reports, geometry records and mapped readbacks. Repeating the merged GDS extraction requires KLayout.
