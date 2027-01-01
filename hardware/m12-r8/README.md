# X288 M12 R8 | A Transformer with arbitrated SRAM

[14-page design review](X288-M12-R8-EN.pdf) · [Interactive bank replay](Explore-M12-R8.html) · [Run table](X288-M12-R8-cycles.csv) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r8)

One complete eight-token decoder block runs on **256 simulated cores** with **32 single-port SRAMs**. Every tensor crosses stage boundaries through banked memory. A three-client round-robin arbiter at each bank schedules operand reads, result writes and incoming weights. The fastest tested configuration completes in **1,522 RTL clocks** including input and output.

[![Placed R8 compute tiles and central SRAM banks](synthesis/results/floorplan.svg)](synthesis/README.md)

## Two physical milestones

| Scope | Completed | Open work |
| --- | --- | --- |
| [Full eight-unit block](synthesis/README.md) | Technology mapping, detailed placement of a core master, top placement using 256 copies of that abstract, 32 SRAMs and 243,904 additional cells | Characterized core timing, complete power network, clock tree, routing, extracted timing and physical verification |
| [One isolated arbitrated bank](physical/README.md) | Power grid, clock tree, routing, parasitic extraction, functional gate replay, physical supply probes and [GDS](physical/evidence/m12_bank.gds.gz) | Signoff DRC, transistor-level LVS, variation and power integrity |

The target is the open **IHP SG13G2 process at 130 nm**. The design has no measured silicon frequency, energy result, 2 nm timing model or manufacturing approval. The separate one-bank layout reached positive setup and hold slack for the three library cases at a 10 ns period. The narrowest hold margin was 0.06092 ns. The router reported zero final markers and skipped unsupported enclosure rules. A bank-level timing result does not set the block clock.

## What changed

The [complete RTL](rtl/m12_transformer.sv) implements RMSNorm, Q/K/V projections, scaled causal attention, context and output projections, two residual paths and a 32-to-64-to-32 ReLU branch. Each of the 256 cores accepts 136 DOT2 beats, producing 69,632 signed byte products per block. The eight engines reuse their arithmetic for RMSNorm and softmax.

| R8 configuration, seed 288 | Last load commit | End-to-end clocks | Combined cell and SRAM area |
| --- | ---: | ---: | ---: |
| One row engine, serial | 1,089 | 5,398 | 26.5044 mm² |
| One row engine, overlapped | 1,146 | 4,446 | 26.5044 mm² |
| Eight row engines, serial | 1,089 | 2,318 | 27.4420 mm² |
| Eight row engines, overlapped | 1,201 | **1,522** | 27.4420 mm² |
| Eight row engines, overlapped with stalls | 1,352 | 1,633 | 27.4420 mm² |

At fixed load policy, the eight-unit design saves **65.77% of the clocks** for **3.54% more cumulative mapped area**. At fixed eight-engine architecture, overlap saves 34.34% of the clocks. The latter run sees 130 bank-clocks with three simultaneous requests. A pending request loses at most twice. All five outputs agree byte for byte.

[R7](https://github.com/LuxuriantTech/X288/releases/tag/m12-r7) took 1,161 clocks using behavioral multi-read stores and different side logic. R8 takes 361 more clocks, a 31.09% increase. R8 enforces real scheduling limits and pays for SRAM reads, data reordering and writebacks. The two designs do not isolate memory cost. Only R8 has the mapped and placed hierarchy described here.

## Verify the evidence

Extract the ZIP and use Python 3.11+ in this directory. Keep LF endings in a Git checkout. The default check verifies archived data with the standard library. Live simulation requires Icarus Verilog 13 with `iverilog` and `vvp` on PATH.

```sh
python -B -S audit.py
python -B -S audit.py --rtl
python -B -S audit.py --full
```

- The default parses the complete compressed bus traces, verifies the grant policy, checks SRAM contents and readback, reconstructs the numerical outputs, verifies the component tests and audits the mapped netlists, placement geometry and physical evidence.
- `--rtl` adds the [memory](memory/README.md) and [row-engine](math/README.md) benches plus five integrated runs. `--full` runs all **13 integrated cases**. The recorded Windows and Linux runs agree. See [the trace protocol](sim/README.md).
- The GitHub workflow builds Icarus from [the pinned v13.0 source](https://github.com/steveicarus/iverilog/tree/dfeee909ed9f20b4870dd93423156c0170c0e1ff) for the R8 full suite. The separate [synthesis replay](synthesis/README.md) and [bank implementation flow](physical/README.md) describe how to regenerate the physical files. The ordinary audit does not repeat those EDA runs.
- Download the HTML and open it locally to inspect every bank and clock. Select the eight-engine overlapped run and clock 160. Bank 16 grants B, D and A on successive edges. Regenerate the HTML and CSV with `python -B -S viewer.py` and the report with `python -B report.py` using ReportLab 4.4.10. Use a separate working copy for regenerated files.

This experiment uses three untrained input and weight fixtures. It does not evaluate a full model, training, long context, MLPerf or performance relative to NVIDIA. The [R6 study](https://github.com/LuxuriantTech/X288/releases/tag/m12-r6) describes earlier, separate host-GPU runs.

Original software and RTL use [Apache-2.0](LICENSE). See [NOTICE](NOTICE) for the included IHP models, GDS masters and IBM Plex fonts.
