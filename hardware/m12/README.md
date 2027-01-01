# X288 M12 R1 | 576 GB compute GPU study

[Engineering report and 37 electrical sheets](X288-M12-R1-EN.pdf) · [Interactive carrier](Explore-M12.html) · [KiCad project](board/kicad/M12.kicad_pro) · [Mechanical assembly](mechanical/M12-integrated.step) · [Die drawing](die/floorplan.svg)

**Engineering preview. Do not manufacture, connect or energize.** R1 provides a new routed 24-layer carrier against explicitly modeled component interfaces. It has no production GPU, approved component set, N2 sign-off or physical performance result.

![M12 compute die plan and local memory interfaces](die/floorplan.svg)

## What is new

| Work | Evidence | Limitation |
| --- | --- | --- |
| [Compute die](die/README.md) | Four provisional 20 × 20 mm dies, 256 proposed SIMT cores and 48,640 modeled SRAM banks across the device. One set of dimensions fits. | Two 9 mm memory interfaces consume all available frontage on a shared edge. Qualified physical macros and full timing closure remain open. |
| [Matrix data flow](die/Feed.md) | Reuse addresses a 32× fresh-feed deficit on a bounded BF16 example. All 16,384 output values match the reference. | Schedule simulation. All shared banks are busy at issue. Another 4 KiB of accumulator state per core must fit. |
| [Memory RTL](rtl/README.md) | A new four-port, twelve-bank fabric maps exactly 576,000,000,000 bytes. It passes 44,555 address checks and a 32 × 512 INT8 multiply against a CPU oracle. | Small SystemVerilog subset, external memory model, ideal one-cycle bank service. No measured HBM bandwidth or GPU inference rate. |
| [Carrier](board/README.md) | 331 references, 180 nets and 7,335 matched contacts. KiCad 10.0.8 reports zero ERC violations, PCB violations, open connections and parity differences. | Passive symbols and custom footprints. No validated ball map, active component behavior, power or channel qualification. |
| [Mechanical model](mechanical/README.md) | 385 named STEP solids, eight mounting holes, 73,920 pair checks. The revised spacing removes 34 overlaps in the growth sensitivity. | Reserved geometry only. Heights, tolerances, cooling hardware and retention need supplier data. |
| [Power and host channel](engineering/README.md) | 25 of 72 operating cases exceed a 1,250 W board allowance. The input estimate for 12.8 Gb/s and 75% activity is 1,109.16 W. | Rack arithmetic and assumed loss terms. No energized tests, verified current rating or PCIe compliance. |

## Which design is current?

R1 enables the Q2 host port, uses sixteen rear conversion modules, changes the host and peer connector allocations, and treats each nominal 48 GB stack as 48 billion addressable bytes for decoder testing. The nominal 576 GB gives a 518.4 GB planning budget after a 10% reserve. Actual production addressing will depend on memory organization, trained capacity, repair and other reservations.

The earlier [memory architecture study](memory/README.md) is included as background and keeps its original Q0 host, older carrier envelopes, binary address tests and FPGA experiments. Only its package geometry anchors R1. The M20 scenarios are separate future options. They are outside this board's design. The preceding software measurements ran on an RTX 4070 Ti and make no prediction about X288 silicon.

## Reproduce

Extract the complete folder into a clean working directory. The default check uses the Python 3.11+ standard library. It verifies the manifest, compares independently exported terminal assignments, reads routed geometry and regenerates the source schematics and component libraries. It also replays the die, matrix schedule, mechanical metadata, engineering and earlier memory checks.

~~~sh
python -B audit.py
python -B audit.py --rtl
python -B audit.py --synth --cad --step
~~~

The second command adds live Icarus Verilog and vvp simulations. The third adds strict generic synthesis with Yosys, a fresh KiCad netlist export and ERC/DRC on a disposable board copy, then Open CASCADE readback of the distributed STEP. Recorded tools were Icarus 13.0, Yosys 0.72, KiCad CLI 10.0.8 and cadquery-ocp-novtk 7.9.3.1.1. Use the same versions for strict comparisons. The [board guide](board/README.md) covers regeneration. Rebuilding the PDF with python -B report.py additionally requires ReportLab, pypdf and KiCad CLI. The original viewer embeds only local data. Run python -B board/view.py to refresh it on a copy.

## Next decision

Obtain the N2 design kit, SRAM compiler, compatible HBM PHY and link abstracts. Route one full quadrant with power and clock distribution. Require vendor-confirmed terminal limits, package channel extraction, regulator stability and fault analysis before committing another board revision. No fabrication files or commissioning instructions are released.

[License](LICENSE) · [Scope and third-party notices](NOTICE) · [Checksums](SHA256SUMS)
