# R8 hierarchical mapping and placement

Both configurations use the same RTL and IHP SG13G2 process inputs. Yosys 0.33 (2584903a060) synthesized the full hierarchy, mapped flip-flops and ran ABC on each module. Instances of the same module share a mapped definition. The 32 synchronous SRAMs remain black boxes. Their LEF footprints are added separately to standard-cell Liberty area.

| Full block | One math unit, PARALLEL=0 | Eight math units, PARALLEL=1 |
|---|---:|---:|
| Standard cells | 1,789,395 | 1,869,248 |
| Flip-flops included above | 201,994 | 208,217 |
| 512 × 32 SRAMs | 32 | 32 |
| Standard cells, mm² | 23.953404 | 24.891002 |
| SRAM footprints, mm² | 2.551037 | 2.551037 |
| Combined area, mm² | 26.504441 | 27.442039 |

The eight-unit configuration adds 79,853 cells and 0.937598 mm² in these two mappings. This includes changes in control, data distribution, row registers and minor changes to mapping within shared modules. Both retain 256 complete cores including their BF16 paths, 64 quantizers, 32 bank controllers and one DMA. Hierarchy preserves general-purpose core logic even when some ports are tied to constants at the array level. Tie cells and buffers count toward area.

## Placement boundary

Only the eight-unit design went through this physical flow. OpenROAD 26Q4-5229-g4460b8d2ae placed one 6,349-cell core including its MAC inside a 453.12 × 453.60 µm tile, assigned its 84 pins and exported the abstract in [core.lef](results/core.lef). The 47.7% utilization refers to the rows inside that tile.

The top netlist replaces only this repeated core with its placed abstract. The 16 rows each contain two groups of eight cores, with two SRAMs in the centre. The SRAMs use the IHP macro LEF. The top includes the actual 32 bank controllers, separate from the independently routed bank experiment. The grid pitch is 499.20 × 498.96 µm. Row cuts leave 7.68 × 7.56 µm horizontal and vertical margins around each macro. OpenROAD assigned all 75 top pins and placed the remaining 243,904 standard cells. Both levels passed detailed placement checks. The [drawing](results/floorplan.svg) uses coordinates from the top DEF.

The chosen 9.1008 × 8.09676 mm outline encloses 73.6870 mm². The fixed blocks and additional cells occupy 57.7299 mm² of the 71.7353 mm² core region, including all whitespace inside the repeated tiles. This gives 80.5% top-level utilization. The mapped area table instead sums leaf cell areas. The calculation uses Liberty values for standard cells while physical placement uses LEF dimensions, which can differ slightly.

No complete-block power grid, clock tree, routing, extracted timing, power estimation, DRC or LVS is claimed. The core abstract has no Liberty timing arcs. The floorplan establishes a geometric fit at the selected dimensions. It does not establish routability, operating frequency, silicon area after closure or a minimum die size.

## Evidence and replay

From the R8 directory, use Python 3.10+ and the standard library for the offline audit.

```sh
python3 synthesis/audit.py
```

The audit checks input and result fingerprints, recounts both compressed mapped netlists, expands instance multiplicities, reconciles Liberty areas with Yosys statistics and compares both builds. It checks component counts and types, placement rows, site alignment, macro coordinates, die bounds, spacing and overlaps directly in both DEF files. It regenerates the drawing for comparison. These structural checks cannot prove logical equivalence or electrical correctness.

- [Eight-unit evidence](results/summary.json) includes [Yosys statistics](results/counts.json), the full [mapped netlist](results/mapped.v.gz), [core placement](results/core.def.gz), [top placement](results/top.def.gz) and [selected log lines](results/flow.txt).
- [Comparison](comparison/summary.json) uses the single-unit [script](comparison/single.ys), [statistics](comparison/counts.json) and [mapped netlist](comparison/mapped.v.gz). The single-unit run ends after mapping.
- [Library inputs](libraries.json) lists six pinned URLs and hashes. Supply the original files together in a local directory. No PDK files are included. Mapping uses the typical standard-cell library at 1.20 V and 25 °C.

Run on Linux with the referenced Yosys, its matching yosys-abc and OpenROAD on PATH. Set IHP to the directory containing the six files. Use fresh scratch directories. The scripts use one OpenROAD thread and split global placement, legalization and checking into separate processes to limit memory use.

```sh
python3 synthesis/replay.py --ihp "$IHP" ./scratch-eight
python3 synthesis/audit.py ./scratch-eight/results
python3 synthesis/replay.py --ihp "$IHP" --single ./scratch-one
```

The last command checks a fresh one-unit mapping against the released eight-unit results. Compare generated summaries and counts first. Solver versions, ordering and gzip implementations can change exact artifact hashes. The released scripts assume the accompanying tool output formats.

The flow log retains Yosys messages about register expansion of small RTL arrays, unsupported scan-cell expressions in unused library entries and unknown submodule areas in local module reports. The audit expands those submodules recursively and checks that every leaf resolves to a standard cell or the expected SRAM. OpenROAD also reports the omitted timing model for the placed core abstract.
