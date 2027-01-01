# Ardoise X288 | One GPU with local high-bandwidth memory

[Engineering report](X288-Local-Memory-EN.pdf) · [Interactive layout](Explore-X288.html) · [M20 drawing](mechanical/X288-M20-Overview.svg) · [M12 CAD](mechanical/X288-M12-Concept.step) · [M20 CAD](mechanical/X288-M20-Concept.step) · [Source register](docs/Sources.md)

**Engineering study with a working digital simulation. No fabricated GPU, approved electrical design or manufacturing authorization.** Do not use the models as production drawings.

The objective is a single AI compute device. Four dies share one address space and attach directly to local memory stacks. No host memory, SSD or peer GPU enters the VRAM figure. [The previous software release](https://github.com/LuxuriantTech/X288/releases/tag/v2.5.0) tested different code on an RTX 4070 Ti. Its measured gains do not predict the proposed chip's speed.

## Choose a physical target

| Candidate | Local memory | Status |
| --- | ---: | --- |
| M12 with twelve 36 GB HBM4 stacks | 432 GB | Evaluate a separate controller and package configuration using a documented density. |
| **M12 with twelve 48 GB HBM4E stacks** | **576 GB** | First engineering target. Obtain stack drawings, PHYs and a package feasibility review. |
| M20 with twenty 48 GB HBM4E stacks | 960 GB | Larger package on a future manufacturing roadmap. |
| M20 with twenty 64 GB HBM4E stacks | 1,280 GB | Conditional upper scenario. Both density and packaging require confirmation. |

These figures count nominal stack capacity. The workload budget reserves 10%. The proposed N2 logic, memory PHYs, mechanical dimensions and bandwidth targets have no foundry sign-off. [Samsung](https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples) distinguishes samples from planned densities. [TSMC](https://pr.tsmc.com/english/news/3302) places its 20-stack example in 2028.

## Inspect the implementation

- [Compute architecture](docs/Architecture.md), [physical design and release gates](docs/Physical-design.md) and [component requirements](docs/Components.csv) describe the GPU functions and the work to qualify them.
- [Mechanical reservations](mechanical/README.md) include named STEP solids, coordinate lists and the old-board interference check. Open the interactive HTML directly in a browser to compare the packages, carrier and separated layers. Its slider shows an analytical bound.
- [Memory model](model/README.md) includes five memory scenarios, address round trips, 70 workload budgets and 105 traffic cases. [The placement experiment](docs/architecture.json) compares two assignments of the same pages.
- [Vector engine](rtl/README.md) and [four-engine cluster](system/README.md) implement a small integer data path. The live example retrieves a four-by-four weight matrix by supervised updates under CPU control. A sparse testbench exercises high addresses without allocating hundreds of gigabytes. The full SIMT target, HBM and floating-point training are outside this executable subset.
- [FPGA experiment](fpga/README.md) connects those four engines to small RAM windows. After placement and routing, only the staged mapper cleared the internal 50 MHz target, at 60.10 MHz estimated. The other builds reached 13.38 and 35.08 MHz. The staged design adds two cycles per memory request. No board was programmed.

## Reproduce

Extract to a clean directory and run the first command before editing. The basic audit needs only CPython 3.11 or later. It checks every delivered file, recomputes the models and inspects stored hardware results. Add Icarus Verilog and vvp to PATH for the second command. The third command adds a strict generic synthesis comparison with Yosys 0.72. The saved HDL run used Icarus 13.0.

~~~sh
python -B audit.py
python -B audit.py --rtl
python -B audit.py --synth
~~~

Work on a copy when regenerating files. [The CAD guide](mechanical/README.md) describes the optional Open CASCADE dependency. Rebuilding the report requires ReportLab. The archived rendering used ReportLab 4.4.10 with the bundled IBM Plex fonts. Each regeneration may change the archive checksums.

~~~sh
python -B architecture.py
python -B report.py
~~~

## Next engineering decision

Request an N2 floorplan of one M12 quadrant with actual interface and SRAM macros. The north or south edge currently allows only 10 mm per PHY before overhead. Test whether all three PHYs meet reach and power constraints. The 20-stack board study overlaps 47 existing P06 footprint origins when overlaid on that old design. A new layout is necessary.

The project includes [license information](LICENSE), [scope](NOTICE) and [font terms](docs/IBM-Plex-OFL.txt).
