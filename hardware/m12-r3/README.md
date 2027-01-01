# X288 M12 R3 | Registered requests and mixed-precision compute

[12-page design review](X288-M12-R3-EN.pdf) · [Offline viewer](Explore-M12-R3.html) · [Physical evidence](physical/README.md) · [HBM plan](hbm/README.md) · [Download the archive](https://github.com/LuxuriantTech/X288/releases/tag/m12-r3)

**The 64-engine INT8 test circuit now passes the nominal 3.5 ns screen in the academic GT2N kit.** It also passes a 2.85 ns static timing test under an artificial ±5% early/late cell delay shift. At 2.80 ns the shifted setup test fails. The design has no measured silicon frequency.

Open the HTML file locally after downloading it. The viewer contains its own data and needs no server. Choose a block, inspect occupancy or registers, and select a tested clock period. Only the R3 engine has a separate shifted-period sweep.

## Scope of the evidence

| Routed test block | Cells | Period | Setup slack | Hold slack | Final supported markers |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Mixed core](core/README.md) | 9,227 | 1 ns | +50.629 ps | +4.253 ps | 0 |
| [Ordered memory tile](tile/README.md) | 9,452 | 1 ns | +126.869 ps | +5.641 ps | 0 |
| [R2 reroute control](diagnosis/README.md) | 155,858 | 3.5 ns | −76.384 ps | −0.500 ps | 0 |
| [R3 INT8 engine array](engine/README.md) | 129,979 | 3.5 ns | +737.311 ps | +8.940 ps | 0 |

All four runs use one 0.7 V, 25 °C library. The router skipped LEF58 enclosure cases without CUTCLASS on V1–V8. The parasitic model excludes a real power grid, package and memory PHY. A zero count covers only the supported router checks.

- **R2 control.** The published corrected layout had 6,638 markers. Spreading cells around fixed registers and clock instances removes the supported markers while retaining the same connectivity digest after collapsing non-inverting buffers. Output setup and register hold still fail. The [R2 source and evidence](https://github.com/LuxuriantTech/X288/tree/m12-r2/hardware/m12-r2) are unchanged.
- **R3 request path.** Three arbiters serve stripes of 22, 21 and 21 engines. The interface registers the offer and its parity. Extraction-guided repair adds 78 and then 124 buffers. At 2.85 ns the shifted margins are +29.919 / +5.002 ps. The same ideal case takes **407 cycles versus 397** in R2. Different schedules sample different backpressure. There is no demonstrated workload speedup.
- **Mixed precision.** The distinct core supports four accumulator contexts, bounded BF16 × BF16 with FP32 accumulation, and signed INT8 dot pairs. The ordered tile uses one of those contexts to read operands and write a result. The 64-engine circuit does not contain 64 copies of this mixed core.
- **Memory.** Twelve proposed 48 GB stacks would provide 576 GB. Moving each pair of PHYs inward by 50 µm per PHY and each side PHY by 150 µm leaves 300 µm of extra common width after two 200 µm end reserves. H1 needs 10,240 signal reassignments. The minimum stack-field rim has just 5 µm to spare. The [planning GDS](hbm/X288-M12-R3-HBM.gds) contains 30,720 ideal projected traces across four layers.

![Memory interface options and displacement](hbm/comparison.svg)

## Reproduce

Keep the R2 and R3 directories together. The release ZIP includes both under `hardware/`. In the repository or extracted ZIP, run the following from `hardware/m12-r3`.

~~~sh
python3 -B -S audit.py
python3 -B -S audit.py --rtl
python3 -B audit.py --geometry
~~~

Python 3.11 or newer is required. The first command checks source hashes, regenerates the data behind the viewer, recalculates geometry and reads the compressed placements. It compares archived functional traces and static timing reports. The second runs the RTL and 31 fault-injection controls with Icarus Verilog. The last reopens the GDS with the KLayout Python package and tests four independent 1 nm corruptions. The two optional switches may be combined. Generate new experiments outside the release folder because [SHA256SUMS](SHA256SUMS) covers all its files.

See [physical replay](physical/README.md) to remap the logic, route and extract the designs or run the archived mapped cells against the benches. The PDF generator uses ReportLab 4.4.10 and the included IBM Plex fonts. Regenerate the HTML with `python3 -B -S viewer.py` and the review with `python3 -B report.py`.

## Remaining gates

The next useful integration experiment is a small multicore tile array with multiple active contexts and an explicit SRAM interface. Obtain authorized SRAM, memory PHY and foundry models before extrapolating to the 22 × 20 mm compute rectangles. The carrier, 48 V input, PCIe channel and cooling remain unqualified. R3 makes no board release. Do not fabricate or power the research drawings.

No production N2 process, full chiplet, manufactured GPU, live HBM hardware, MLPerf result, power or cost reduction, or comparison against a commercial NVIDIA system is established here. Software benchmarks on the RTX 4070 Ti have a separate release history.

[License](LICENSE) · [Attribution and research boundaries](NOTICE)
