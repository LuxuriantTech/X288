# R4 logic implementation and timing evidence

This directory separates a functional design including memory from two standard-cell experiments with external RAM ports. It contains no production technology kit or fabricated memory. All picosecond values below come from one academic GT2N typical library at 0.7 V and 25 °C.

## What was synthesized and routed

1. [logical.py](logical.py) reads the entire dispatcher hierarchy, optimizes it in Yosys and retains four synchronous 1,024 × 33 arrays. The structural check counts four mixed cores. Icarus executes both complete workloads on the optimized Verilog. See [logical.json](logical.json).
2. [split.py](split.py) derives explicit per-bank read and write enables, 10 row bits and two 33-bit data buses from the original SRAM source. Each bank needs 78 boundary pins. Arbitration, response selection, parity and the data path remain in the logic. Both routed tops use low-bit addressing.
3. [cluster.ys](cluster.ys) and [dispatch.ys](dispatch.ys) map to GT2N cells. The matching Tcl scripts place cells, synthesize the clock tree and route signals. [extract.tcl](extract.tcl) and [stress.tcl](stress.tcl) extract interconnect parasitics and evaluate early and late cell-delay sensitivity. [eco.tcl](eco.tcl) reads the routed database and extracted parasitics, fixes existing cell locations, repairs hold under a 5% shift, then routes again. The original constraints apply at final extraction.
4. The archived DEF and cell netlist each have an uncompressed digest in the corresponding `identity.json`. [check.py](check.py) checks placement rows, coordinates, overlap, signal routing records, timing and marker evidence, the short functional replay and the [density maps](density.json). Each map counts cell origins in a 64 × 64 grid, with index zero at the bottom. It cannot certify detailed-rule coverage or LVS.

| Routed logic | Direct cluster | Two-stream dispatch |
| --- | ---: | ---: |
| Input arrival, ps | 250–500 | 40–150 |
| Pins including 312 RAM pins | 1,804 | 566 |
| Cells / sequential cells | 60,953 / 5,198 | 75,687 / 5,401 |
| Die box, µm | 84.378 × 84.384 | 89.46 × 89.424 |
| Initial worst hold, ps | −7.532 | −28.296 |
| Buffers added | 40 | 91 |
| Extracted setup / hold at 2,850 ps | +537.641 / +8.995 | +406.812 / +8.755 |
| At 2,850 ps with ±5% cell delay | +506.685 / +5.262 | +343.057 / +3.273 |
| Final supported route markers | 0 | 0 |

The direct top requires a different arrival window. Do not rank the two designs by slack. The dispatch trial is the reference because it includes scheduling and retains the original 40–150 ps window. The clock uncertainty is 45 ps for setup and 15 ps for hold. The input transition is 20 ps. See [dispatch constraints](dispatch/constraints.sdc) and [direct constraints](cluster/constraints.sdc).

[Trials](trials.json) retain the failed wide-interface buffer limits, the rejected parameter setting, the alternate pin placement and the results before repair. With dispatch and the routed layout held fixed, the [nominal sweep](dispatch/periods.json) passes at 2,450 ps and fails at 2,400 ps. The [5% sweep](dispatch/periods_5.json) passes at 2,550 ps and fails at 2,500 ps. The 1,000 ps nominal trial has 3,580 failed setup endpoints. The sensitivity shift is applied to cell delays. It is not a characterized process corner.

## Functional boundary

The short mapped-cell check uses one complete training update and 30 digit scores. It checks all 289 output words in 1,616 direct cycles or 1,637 dispatch cycles. The complete mapped dispatch tests use all 4,029 descriptors. [Serial](dispatch/full_serial.txt) and [parallel](dispatch/full_parallel.txt) capture the end cycle and 859 host readbacks apiece. [full_gate.py](full_gate.py) compares them with the corresponding RTL records. Mapped simulation derives logic functions from Liberty and uses external ideal synchronous memory models. There is no SDF back-annotation. Internal activity and all intermediate writes are checked at RTL only.

## Replay on Linux

The archive audit needs no third-party packages. The live experiments used Python 3.12, Icarus 12, Yosys 0.33 and OpenROAD 26Q4-5229-g4460b8d2ae with two threads. Put the tools on PATH. The optional fetch downloads the [pinned GT2N archive](https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a) and verifies the archive and seven individual files. See [platform terms](GT2N-LICENSE.txt) and [cell notices](GT2N-CELLS.txt). To use an existing matching platform, omit `--fetch` and point `GT` at the directory containing `lib`, `techlib` and `lef`. Use a fresh output directory for each command.

```sh
# Start at the R4 root and keep all scratch files outside it.
python3 -B -S physical/check.py
python3 -B -S physical/full_gate.py
python3 -B -S physical/logical.py --synth
work=$(mktemp -d)
GT="$work/gt2n"
python3 -B -S physical/replay.py --platform "$GT" --fetch
for top in cluster dispatch
do
  python3 -B -S physical/replay.py --platform "$GT" --run "$top" --extract-only --out "$work/$top-rcx"
  python3 -B -S physical/replay.py --platform "$GT" --run "$top" --gate-only --out "$work/$top-gates"
done
python3 -B -S physical/replay.py --platform "$GT" --run dispatch --full-gate --out "$work/full"
python3 -B -S physical/replay.py --platform "$GT" --run dispatch --out "$work/route"
```

The last command rebuilds the layout from RTL and compares exact hashes. It is sensitive to tool, library and placement differences. Inspect the logs if it reports drift. Use `--run cluster` and a different output path to rebuild the wide comparison. The shorter extraction and functional paths start from archived layouts or netlists.

## Limits

The physical runs stop at the four RAM boundaries. There are no characterized memory arcs, placed RAM macros, actual power grid, package nets, multiple PVT corners, crosstalk signoff, EM/IR results or foundry DRC/LVS. The router reports unsupported LEF58 enclosure cases without CUTCLASS on V1–V8. Empty marker and electrical reports apply only to enabled checks. Unloaded outputs and per-layer exclusions remain visible in [results.json](results.json). No product frequency, wattage or cost can be inferred from these trials.
