# R8 physical study | One arbitrated SRAM bank

[Integrated GDS](evidence/m12_bank.gds.gz) · [Routed DEF](evidence/routed.def.gz) · [Cell netlist](evidence/routed.v.gz) · [SPEF](evidence/routed.spef.gz) · [Constraints](evidence/final.sdc.gz) · [Summary and hashes](summary.json)

The [three-requester bank](../memory/m12_bank.v) with `FAIR=1` uses one synchronous IHP SG13G2 512 × 32 SRAM, or 2 KiB. Its arbiter, request muxes and response logic share the same 130 nm layout as the memory. At a **10 ns clock** the reimported design has positive setup and hold slack in all three library cases. These results cover one bank in isolation. They do not establish the frequency of a multi-bank system or a processor.

## What was implemented

| Stage | Result | Record |
| --- | --- | --- |
| Yosys synthesis | 356 standard cells plus one macro. The 3,129.7644 µm² cell estimate omits the macro. | [Mapping](build.ys), [log](evidence/synth.log) |
| Floorplan | 540 × 355 µm die box, 0.1917 mm². The 416.64 × 191.34 µm macro sits at (61.44, 112.44) µm without reflection. | [Floorplan](floor.tcl), [log](evidence/floor.log) |
| Placement and clocks | Seven clock sinks, six flip-flops and one SRAM. CTS inserts five buffers and a latency-balancing buffer. Hold repair inserts 83 delay cells. | [Placement](place.tcl), [log](evidence/place.log) |
| Detailed routing | 501 standard cells plus one SRAM, 664 regular nets and two supply nets. The final DRT iteration reports 28,946 µm of wire and 2,601 vias. | [Router log](evidence/route.log) |
| DEF reload | OpenROAD reports 84,983 µm² occupied, 57% core utilization. The LEF antenna checker reports zero pin and net violations. | [Reload log](evidence/reload.log) |

The router's marker counts were 280, 109, 151, 2, 2 and 0. The final marker file was empty and OpenROAD reported a routed design. The subsequent per-layer wire report sums to 28,910.43 µm after postprocessing. These two length summaries use different points in the flow. The [route log](evidence/route.log) records **DRT-0349** skips for unsupported `LEF58_ENCLOSURE` rules without CUTCLASS on Cont, Via1 through Via4, TopVia1 and TopVia2. The resizer also warns that the selected 410 µm repair length can increase wire delay. The library mapping warnings concern unsupported scan expressions in unused cell types.

## Timing after extraction

[OpenRCX](corners.tcl) reads the [reloaded DEF](reload.tcl) and extracts one nominal network with a 0.1 fF coupling threshold. All 664 regular nets appear in the SPEF. Each timing run reports zero unannotated or partially unannotated drivers. The tests use propagated clocks, setup/hold uncertainty of 0.25/0.08 ns, input delay of 0.4 to 1.5 ns, 0.1 ns input transition, output delay of −0.15 to 1.5 ns and a 25 fF output load. Reset is timed. There are no false paths or multicycle exceptions.

| Library case | Setup slack (ns) | Hold slack (ns) | Timing log |
| --- | ---: | ---: | --- |
| [Typical, 1.20 V, 25 °C](evidence/routed-typ.rpt) | +3.74886 | +0.16986 | [Typical](evidence/typ.log) |
| [Slow, 1.08 V, 125 °C](evidence/routed-slow.rpt) | +0.78202 | +0.06092 | [Slow](evidence/slow.log) |
| [Fast, 1.32 V, logic −40 °C, SRAM −55 °C](evidence/routed-fast.rpt) | +5.45262 | +0.10762 | [Fast](evidence/fast.log) |

All three runs report zero failing paths, zero total negative slack and empty slew, capacitance and fanout violation reports. The limiting slow setup path runs from SRAM output 26 to `rsp_data[26]`. The shortest slow hold margin is on `req_wdata[49]` to SRAM input 17. The fast row mixes temperatures. All rows reuse the same nominal RC network without variation derates. The small hold margin depends on the specified input arrival window.

## Physical and functional cross-checks

[Power distribution](power.tcl) ties VDD! and VDDARRAY! to one VDD grid. VSS! uses the ground grid. Metal1 serves cell rows. A 5 µm ring surrounds the core. TopMetal1 and TopMetal2 straps are 2.2 µm wide at 75.6 µm pitch. Metal5 crosses the memory with 1.6 µm straps at 21.84 µm pitch. OpenROAD checks connectivity at floorplan, placement and route.

* [Rail checks](rails.py) compare the SRAM's Metal4 pin rectangles against the original GDS and locate all 648 Via4 arrays, 11,664 cuts, on the intended power connections in the DEF. [Contact record](evidence/connections.json).
* The [independent GDS probe](probe.py) reconstructs touching geometry from Metal4 through TopMetal2. It finds two distinct labeled supplies and traces all 104 strips to the intended grid, including 36 VDD!, 32 VDDARRAY! and 36 VSS! strips. [Probe record](evidence/probe.json).
* [Netlist checks](signals.py) match 1,214 cell terminals, 169 signal I/Os and all 188 SRAM signal endpoints between the routed Verilog and DEF. The macro has 77 functional connections, 33 high straps and 78 low straps.
* The [routed gate test](evidence/gate.log) reuses the [bank testbench](../memory/tb_bank.sv), removing only the instance parameter override from a temporary copy. It passes 16,721 cycles, including 10,007 reads and 6,336 writes. It checks grants, responses, memory address, write data and control pins with IHP behavioral SRAM and Liberty-derived cell functions. No timing delays are back-annotated.

The upper-metal probe does not establish transistor-level LVS. Routing and antenna results cover the implemented tool checks only. The study omits foundry signoff, full-chip integration, pads, manufacturing fill, power integrity and measured silicon performance.

## Reproduction

Run these commands from this directory. The offline audit uses Python 3.11+ standard library only. It checks the stored artifacts and reports, rebuilds expected test vectors, compares signal and supply connections and rejects five injected corruptions. It does not launch EDA software.

```sh
python3 -B -S audit.py
```

For physical replay, use Linux with Yosys 0.33 (2584903a060), its ABC, OpenROAD 26Q4-5229-g4460b8d2ae, Icarus Verilog and vvp 12.0. Use a fresh directory for each output. The first command downloads and hashes the [pinned inputs](sources.json). Omit `--fetch` to verify an existing flat directory with these filenames.

```sh
python3 -B -S replay.py --platform /tmp/r8-kit --fetch
python3 -B -S replay.py --platform /tmp/r8-kit --stage full --out /tmp/r8-bank
```

The full run uses two OpenROAD threads. It compares mapped and routed netlists, routed DEF, SDC, SPEF, timing reports and the gate test. Only SDC and SPEF date fields are normalized for these comparisons. Archived logs substitute generic platform, tool and run directories for machine paths. For narrower runs select `synth`, `extract` or `gate` with a fresh output directory. Extraction and gate simulation can start directly from archived results.

The separate layout check needs KLayout's Python package 0.30.14. It reconstructs the hierarchical GDS from the archived DEF, replaces abstract masters with original physical geometry and checks the regenerated file and supply probes. Two negative tests short the upper rails or disconnect TopVia2 on private copies.

```sh
python3 -B replay.py --platform /tmp/r8-kit --stage layout --out /tmp/r8-layout
python3 -B test_probe.py
```

## Source credits

The integrated study layout embeds standard-cell and SRAM masters from [IHP Open PDK](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.ref), copyright 2023 and 2025 IHP PDK Authors, under the [Apache License 2.0](../memory/models/LICENSE). This work adds the placed instances, interconnect and power grid. [OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/81d3e8f335dfeac866a6e60726a3b3be13dd0e12/flow/platforms/ihp-sg13g2) provides the external track definitions, stream map and RC setup. The flow and independent checks adapt the X288 M12 R5 physical study.
