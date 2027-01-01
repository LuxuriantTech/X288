# X288 M12 / Compute die feasibility

**Decision: keep 20 × 20 mm provisional.** One set of trial rectangles fits. The two HBM4E interfaces sharing an edge use every millimetre allowed by the proposed corner and separation rules. The 64-core trial has 0.1601 mm² spare per tile. A second full register-file copy alone exceeds that margin. No N2 macro abstracts, mapped GPU netlist, extracted interconnect, qualified electrical channel or supply commitment backs the trial.

[Floorplan](floorplan.svg) · [Placed regions](floorplan.csv) · [Results](results.json) · [Interface endpoints](interfaces.csv)

![Monochrome die plan, representative core and orientation of the four masks in the package](floorplan.svg)

## What is fixed

The companion X288-Memory study supplies [M12 target counts](target.json), extracted from its docs/architecture.json, and the unchanged [mechanical reservations](M12-zones.csv). Its Architecture and Physical-design documents define 32-thread warps, four schedulers per core, the two links per die, the PCIe Gen6 ×16 target, stack ordering and two handed layouts. No N2 LEF, Liberty, GDS or OASIS physical design data was found in the project outputs reviewed. Earlier FPGA or small-engine RTL results contribute no area or speed assumptions.

Each of four dies has eight rows of eight SIMT cores. Each core has 128 vector lanes and two 16 × 16 × 4 BF16 matrix pipes with FP32 accumulation. This means 131,072 ideal MAC slots per die. Slot counts do not establish issue rate. Each die owns three stacks, 6,144 data signals and 96 channels. Only Q2 enables its host endpoint. Each die reserves the same area. The archived memory study used Q0. The south-facing contact field on the new carrier favors Q2. Q0/Q3 use mask A at 0°/180°. Q1/Q2 use a **separately drawn** mask B at 0°/180°. The generator reflects abstract coordinates to define B. Legal physical variants of all hard macros remain to be obtained.

### Public anchors and evidence limits

* [TSMC, N2 platform](https://research.tsmc.com/page/transistor-structure/59.html) reports a densest SRAM macro near 38 Mb/mm². [Chang et al., TSMC, 2025](https://research.tsmc.com/page/memory/4.html) report 38.1 Mb/mm² and a 0.021 µm² high-density bitcell. The study treats Mb as one million bits and uses **macro density** once. Dividing 56 MiB of payload by that reference gives 12.330 mm² before ECC, extra capacity or port penalties. This number is a comparison point, with no guarantee the compiler supplies any requested bank.
* [Samsung, HBM4E samples](https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples) describes a 48 GB, 12-layer sample and 14 Gb/s operation. [Cadence, HBM4E PHY](https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html) lists 32 channels and 2,048 data bits at up to 12.8 Gb/s. That example falls short of 14 Gb/s. Even assuming matching stacks, the corresponding package pin ceilings are 39.3216 and 43.008 decimal TB/s. Neither source supplies the X288 pin map, hard-IP dimensions, matching N2 qualification or reach.
* All cell costs, aspect ratios, bank choices, density discounts, keep-outs, link organization, clocking efficiency, pitches, layer counts, route budgets and utilization below are **engineering hypotheses**. The design has no inferred foundry rules. The vendor publications support only the narrow observations above.

## Per-die ledger

| Non-overlapping reservation | mm² |
| --- | ---: |
| 0.30 mm seal exclusion on all sides | 23.6400 |
| Three 9.0 × 1.8 PHYs and three 9.0 × 0.6 controller/training bands | 64.8000 |
| Two 10 × 1.6 die links and two 10 × 0.6 adapters | 44.0000 |
| Host including endpoint, 4.5 × 2.4 | 10.8000 |
| Boot/firmware, DMA, page walks, clocking, dispatch and DFT | 27.2400 |
| Local routing channels | 25.9584 |
| NoC and power cross | 21.6320 |
| Core SRAM envelopes with bank clearance | 41.8441 |
| Matrix, vector and remaining logic including utilization loss | 107.6775 |
| Spare inside 64 tiles | 10.2480 |
| Fragmented unused interior outside tile array | 22.1600 |
| **Total** | **400.0000** |

The 14.4 mm square array reserves six 0.16 mm gaps and a central 0.8 mm lane in each axis, leaving eight 1.58 mm tiles per side. The two central strips share one intersection. The cross and narrow channels reserve space for global wiring, power and switches. Local cell utilization absorbs local routing only. The ledger credits no fragmented leftover area to a failing tile. Power grid widths, vias, decap, clock skew, local queues, switch capacity, firmware SRAM, analog isolation and spare logic all require implementation within these pools. There is no EM/IR, thermal or timing result.

### Bank and port request

[sram.csv](sram.csv) gives per-core counts. Every logical word is 64 data bits with eight trial check bits for a possible SECDED implementation. The model rounds 2% spare rows up per bank. Words are packed into a 72-bit physical width before any compiler granularity. A different width, row multiple or port implementation requires re-costing. The 64-bit organization may require subword write masking, ECC read-modify-write or forwarding for 32-bit operands.

| Per core | Banks × words | Port trial | Density as fraction of 38.1 | Payload |
| --- | --- | --- | ---: | ---: |
| Register file | 128 × 256 | 2R1W | 0.24 | 256 KiB |
| Shared | 32 × 512 | 1R1W | 0.45 | 128 KiB |
| L2 slice | 16 × 4,096 | 1RW | 0.75 | 512 KiB |
| Tags, instruction and L1, each | 4 × 1,024 | 1RW | 0.55 | 32 KiB |
| Panel buffers | 2 × 1,024 | 1R1W | 0.40 | 16 KiB |

L2 tags provision one 64-bit slot per 128-byte line. The register file holds 65,536 FP32 words. Two simultaneous 64-bit reads per RF bank provide 16,384 data bits per ideal tick, against 12,288 bits for three FP32 sources across 128 lanes. That comparison assumes balanced requests and full-width packing. It excludes conflicts, address restrictions and concurrent matrix reads. Reading each L2 bank once gives 128 bytes per tick and leaves no same-tick write slot on those 1RW banks. Two panel banks alone cannot deliver fresh 16 × 4 and 4 × 16 BF16 operands to both pipes every tick. That would require 512 bytes/tick before reuse, against 16 bytes/tick from those banks. A local reuse schedule, wider banks or dedicated operand delivery must resolve this **32× gap** before claiming full issue.

Across the die, the primary payload is 16 + 8 + 32 = 56 MiB. Auxiliary storage adds 7 MiB. With spare rows and check bits, 607,104,000 stored bits occupy 41.8441 mm² at the assumed per-class densities and 85% bank packing. For each class, area in mm² equals stored bits divided by (38.1 million × density fraction × 0.85). The [bank template](banks.csv) places 190 rectangles per tile, selecting an integer grid that minimizes log aspect-ratio error and scaling both dimensions by √0.85. It is an area allocation. Real wordline shape, compiler rounding, test collars, power pins and halos can invalidate it.

## Compute thresholds and alternatives

All logic costs are trial **cell area before placement utilization**. Two banks of 1,024 MAC slots at 300 µm² each, 128 vector lanes at 1,400 µm² each and 0.30 mm² for schedulers, control, address generation, special functions, local data movement, accumulation support and other logic total 1.0936 mm². The case uses 65% standard-cell utilization. Each tile has 2.4964 mm² gross, 0.653814 mm² of storage and **1.197681 mm² of usable cells**. Holding the non-matrix assumption fixed gives a ceiling of **350.82 µm² per MAC slot**. A measured implementation below 59.35% utilization misses the base area requirement. These thresholds are supplier questions, independent of any transistor-density extrapolation.

| One change from the base | Remaining tile area, mm² |
| --- | ---: |
| Base | +0.1601 |
| All effective SRAM densities × 0.75 | −0.0578 |
| Full RF duplication | −0.1505 |
| 400 µm² per MAC slot | −0.1550 |
| 55% cell utilization | −0.1458 |

In [sweep.csv](sweep.csv), 79 of 288 combinations clear the tile inequality. The grid crosses density multipliers 0.50/0.75/1/1.25, utilization 55/65/75%, MAC costs 200/300/400/500 µm², RF copies 1/2 and channel widths 0.12/0.16/0.20 mm. Sweep counts are **not probabilities**. [relief.csv](relief.csv) keeps all 64 L2 slices and tags, HBM and channels while changing cluster count. At 400 µm² per MAC and one RF copy, eight clusters exceed aggregate tile area by 9.92 mm². Seven leave 9.57 mm². This is an aggregate bound that needs a fresh placement and NoC design. Fewer cores cannot cure a frontage violation.

## Interfaces, escape and reach

* Two north or south PHYs share 20 mm. Deduct two 0.30 mm seal widths, two 0.40 mm corner allowances and a 0.60 mm central separation. Equal frontage is **9.00 mm each**, leaving zero slack. At 9.5 mm each, the pair misses by 1.0 mm. The third PHY shares a side with host I/O. Increasing all PHY depths to 2.1 mm clashes with the fixed array. The geometry test also checks the actual controller, adapter and uncore rectangles.
* Each HBM port budgets 2,048 data plus 512 hypothetical non-data signals. At 45 µm pitch, a 9 × 1.8 mm grid gives 200 × 40 sites. Reserving half for power, returns and exclusions leaves 4,000. Three usable crossing layers with 6 µm effective pitch and 65% availability yield 3 × floor(1,500 × 0.65) = 2,925 conductors. Two layers miss by 610. At 60 µm bump pitch only 2,250 available sites remain. These counts ignore alignment to the opposite bump grid, crossovers, vias, matching, shielding and shared corridors. They check a single cut at each logic port.
* Each full-duplex die link targets 2 decimal TB/s **per direction**. At 32 Gb/s per single-ended lane and 90% payload efficiency, ceil(16,000 / 28.8) gives 556 lanes per direction. Add 128 trial conductors for overhead to obtain 1,240. Differential signaling would double the data conductors. For PCIe ×16, budget 64 data conductors for two differential pairs per lane plus 32 ancillary. No coding, jitter, loss or current budget is qualified.
* [edge_sweep.csv](edge_sweep.csv) crosses HBM widths 8/9/9.5 mm, depths 1.4/1.8/2.1 mm, bump pitches 40/45/55 µm, track pitches 6/8 µm, layers 2/3/4, link widths 8/10 mm and lane rates 16/32 Gb/s. **105 of 648** pass both outline and per-port counts. These trials do not test physical reach or the 14 Gb/s electrical requirement.
* [interfaces.csv](interfaces.csv) reports XY distances between the PHY center and stack envelope center, opposite link center or board host-zone center. Direct means Euclidean and L1 means Manhattan. Q0 H00/H01/H02 give 8.5/11.9/8.2 mm L1. The four equivalent outer stacks exceed a 10 mm center-based trial. The two die-link paths each span 4.2 mm between PHY centers across a 2 mm die gap. Q2 to the host-zone center is 109.25 mm L1 (139.75 mm from Q0 in the initial study), spanning multiple package and board media. [reach.csv](reach.csv) compares 1.0× and 1.2× these proxies with hypothetical limits. None is a routed pin-to-pin length or an electrical reach bound. No disabled host is counted as a path.

## Use and verification

Run in this directory with standard-library Python 3.10 or later.

~~~text
python -B fit.py --check
python -B -m unittest discover -s . -v
python -B fit.py --expand-banks new-banks.csv
~~~

The first command regenerates outputs in temporary storage and compares bytes. The optional third command writes all 48,640 individual bank placements to a new file. Running fit.py without flags regenerates the released tables, illustration and summary in place. The tests independently check delivered rectangle pairs, bank containment and bit totals, mask orientation, opposite endpoints, sensitivity thresholds, impossible cases and XML parsing. The SVG shows Q0 in detail with an enlarged tile and miniatures for every orientation.

Coordinates in floorplan.csv are lower-left local millimetres, north positive, plus lower-left package coordinates relative to the PCB center. In banks.csv the origin is the Q0 tile's southwest corner. The package transform applies after translation into die coordinates. C00 through C63 identify tiles, M0/M1 identify matrix pipes, MC denotes memory controller, DX/DY and CX/CY identify links and adapters. PTW reserves translation, CMD reserves dispatch and BOOT reserves management. Channel and FREE rows are reservations. The area balance also includes the seal and unassigned interior reported in results.json.

**Next evidence to request.** Obtain a compiled 2R1W RF and all SRAM variants at required corners with physical and timing abstracts. Map an entire cluster and memory subsystem including a demonstrated matrix operand feed. Request qualified HBM4E and link macro variants with legal rotations, edge clearances and partner bump maps. Route the most offset stack first, then all channels together. Validate ESD, power, clocks, timing, SI, test coverage, EM/IR, thermal, DRC and LVS. Reopen die size or package organization if the paired HBM frontage fails.

## BF16 operand delivery follow-up

The [checked tile-reuse proposal](Feed.md) keeps the 32× fresh-feed failure visible. It reuses A across eight column pairs and streams B from all 32 shared banks. Both pipes reconstruct a 64 × 256 FP32 result for K = 64. The schedule still needs 4 KiB of local accumulator state and dedicated wide data paths. Run **python -B feed.py --check** for the separate [cycle and numerical results](feed.json). The 24 physical interface reservations include three disabled PCIe endpoints and both ends of each of four die links.
