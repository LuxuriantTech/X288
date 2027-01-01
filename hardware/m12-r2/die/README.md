# X288 M12 R2 | Chiplet and package fit

**Keep the 22 × 20 mm die and 74 × 70 mm interposer as a provisional geometry.** Four chiplets and twelve 12 × 12 mm stack reservations fit inside the interposer with a 1 mm rim. The package remains 100 × 100 mm. The floorplan explicitly charges each core for the two pipes' alternating FP32 accumulator sets and feed logic. At the trial cell costs it leaves 0.34235 mm² per core. The first fixed-center limit on a uniform increase in HBM PHY width occurs on the side shared with boot and host I/O, at 9.4 mm.

[Revision](revision.json) · [Results](results.json) · [Package coordinates](package.csv) · [All regions](floorplan.csv) · [Tile centers](tiles.csv) · [Port centers](interfaces.csv)

![Monochrome R2 die, enlarged core with two pairs of local accumulator sets and package plan](floorplan.svg)

## What changed from R1

| Quantity | R1 | R2 |
| --- | ---: | ---: |
| Die area, mm² | 400 | 440 |
| Four logic dies, mm² | 1,600 | 1,760 |
| Interposer area, mm² | 4,900 | 5,180 |
| Package area, mm² | 10,000 | 10,000 |
| Tile pitch excluding routing, mm | 1.58 × 1.58 | 1.83 × 1.58 |
| Paired-edge movable headroom, mm total | 0 | 2 |
| Largest HBM center Manhattan distance, mm | 11.9 | 10.2 |
| Die-link center Manhattan distance, mm | 4.2 | 4.2 |
| Q2 host to board-zone center Manhattan distance, mm | 109.25 | 111.25 |
| Tile residual with R2 accumulator and feed charge, mm² | −0.05265 | +0.34235 |

The original R1 layout left **+0.16012 mm²** before the new charge. Applying the same accounting to each design isolates the effect of widening. The added 0.395 mm² per tile comes from 0.25 mm more width across 1.58 mm height. The revised die costs 10% more silicon area and the interposer grows 5.71%. No inference about yield or dollar cost follows.

The four-die architecture retains eight clusters of eight cores per die, four schedulers and 128 vector lanes per core, two 16 × 16 × 4 BF16 pipes per core, and 64 L2 slices per die. It totals 256 cores, 32,768 vector lanes and 524,288 ideal MAC slots. The 12 stack sites represent 384 channels and 24,576 data signals across the package. Q2 alone enables the host. The port inventory has 24 physical reservations, including 12 HBM interfaces, eight endpoints of four bidirectional die links and four host reservations. Three hosts are disabled, giving 21 active endpoints.

## Coordinates and physical checks

All dimensions are millimetres. North is positive Y. Package centers in [package.csv](package.csv) use the substrate center as (0,0). The interposer shares that center. Q0, Q1, Q2 and Q3 are northwest, northeast, southwest and southeast, with centers at (±12, ±11). The 2 mm die separation is unchanged in both axes. The package check tests the substrate against its interposer and every active solid against the interposer. Among the 16 die or stack solids, each pair must separate by at least 1 mm on at least one axis. These are geometric reservation rules only.

In [floorplan.csv](floorplan.csv), x and y denote the lower-left die-local corner of each rectangle, with separate columns for its local center, package corner and package center. Transform a Q0 point (u,v) to Q1 via (22−u,v), to Q2 via (u,20−v) and to Q3 via (22−u,20−v). Then add the destination die's package lower-left corner. For rectangles, reflect both endpoints before choosing the lower-left corner. Q0 and Q3 use mask A, Q1 and Q2 use a **separate mask B**. The south pair rotates the respective masks 180°. The abstract reflection does not establish legal IP orientations. Tile indices follow Q0, with C00 southwest on Q0 and northwest on Q2.

| Q0 port | Package center | Partner center | Manhattan distance |
| --- | --- | --- | ---: |
| H0 | (−6.5, 19.8) | H00 (−6.5, 28) | 8.2 |
| H1 | (−17.5, 19.8) | H01 (−19.5, 28) | 10.2 |
| H2 | (−21.8, 8) | H02 (−30, 8) | 8.2 |
| DX | (−2.1, 11) | Q1 (2.1, 11) | 4.2 |
| DY | (−12, 2.1) | Q2 (−12, −2.1) | 4.2 |

The enabled Q2 port is at (−21.5, −15.25). Its board-zone target (0, −105) lies outside the package. The [reach sweep](reach.csv) applies 1.0× and 1.2× detours to Manhattan center distances. H1 and its three counterparts still exceed a hypothetical 10 mm center budget. No actual pin paths, skew, losses or allowed reach have been derived.

### Three distinct frontage limits

* The paired edge needs two 0.30 mm seal allowances, two 0.40 mm corners and at least 0.60 mm separation. Subtracting these from 22 mm leaves 20 mm for the two PHYs. The present two 9 mm blocks leave **2 mm total** if movable. Their actual separation is 2.0 mm, with 0.30 mm extra clearance at each end. With centers held 11 mm apart, each may expand to 9.6 mm. Recentering with the minimum gap permits 10 mm on this edge alone.
* Side port H2 is centered at local y = 7.00 between BOOT ending at 2.30 and HOST starting at 12.00. Fixed-center expansion is limited to 2 × (7.00 − 2.30) = **9.40 mm**. Moving its center to 7.15 would permit 9.70 mm with both boundaries touching. Thus a common width of 10 mm still fails with the current neighbors. The edge sweep changes all three PHYs together. Its recentered mode also recenters the paired PHYs. Contact is allowed by this screen. Required halos would reduce these limits.
* All three PHY depths remain 1.8 mm with 0.6 mm controllers. A 2.1 mm trial depth collides with reserved geometry. The two die links stay 10 × 1.6 mm with 0.6 mm adapter strips. Host remains 4.5 × 2.4 mm. The aperture test cannot certify pad escape.

The baseline HBM cut budgets 2,048 data conductors plus 512 trial ancillary signals. At 45 µm pitch, 200 × 40 sites with 50% available give 4,000 signal positions. Three crossing layers at 6 µm effective pitch and 65% availability yield 2,925 conductors. Two layers miss by 610. At 60 µm bump pitch only 2,250 positions remain. Each die link assumes 2 decimal TB/s per direction, 32 Gb/s single-ended lanes and 90% efficiency. This needs 556 lanes per direction plus 128 auxiliaries. Host budgets 64 differential-pair conductors and 32 auxiliaries. Partner maps, current delivery, collisions between escape routes and signal integrity are open. [Edge cases](edge_sweep.csv) cross six common widths, two depth choices, two positioning rules, two bump pitches, two track pitches and three layer counts. **18 of 288** pass the combined outline and single-cut counts. The grid has no statistical weighting.

### What remains after a vendor keep-out?

The [explorer](../Explore-M12-R2.html) adds the same provisional reserve at both ends of each PHY. With a clear distance of h at each end, the maximum common active width becomes 9.4 − 2h with the existing centers, or 9.7 − 2h after recentering. The Q0 recentering case moves H1 from 5.5 to 5.7 mm, H0 from 16.5 to 16.3 mm and H2 from 7 to 7.15 mm. Q2 reflects the Y shift. These are alternative frontage scenarios only. The interposer and controller mapping remain at the released positions.

| Additional end reserve | Fixed centers | Moved centers | Headroom at fixed 9 mm width and original centers |
| ---: | ---: | ---: | ---: |
| 0.00 mm | 9.40 mm | 9.70 mm | 0.40 mm |
| 0.10 mm | 9.20 mm | 9.50 mm | 0.20 mm |
| 0.20 mm | 9.00 mm | 9.30 mm | 0.00 mm |
| 0.30 mm | 8.80 mm | 9.10 mm | −0.20 mm |

If the supplier needs 0.20 mm at each end, moving the centers is the only one of these two options that leaves spare width for a 9 mm side PHY. Macro depth and corner access still need independent checks.

## Is a 70 × 70 mm interposer still viable?

For this side-by-side arrangement the minimum half-width equals die width + half the horizontal die gap + side clearance + stack width + rim. Retaining 22 + 1 + 1 + 12 + 1 requires 37 mm. At 70 mm total the outer stacks cross each boundary by 1 mm before allowing any rim.

| Die width / interposer width, mm | X rim, mm | Tile residual, mm² | Interpretation |
| --- | ---: | ---: | --- |
| 22 / 74 | 1 | +0.34235 | Placed design |
| 22 / 70 | −1 | +0.34235 | Side stacks extend outside |
| 21 / 70 | 0 | +0.14485 | Touches both edges |
| 20 / 70 | 1 | −0.05265 | Current accumulator and feed budget exceeds tile area |
| 21 / 72 | 1 | +0.14485 | Candidate for a fresh placement if area pressure dominates |

[Alternative geometry](alternatives.csv) also checks smaller gaps and a hypothetical 10 × 12 mm stack. Cutting the die gap to 1 mm and side clearance to 0.5 mm still yields zero X rim at 22 / 70. Narrowing every stack to 10 mm restores the clearance but requires a different supplier outline. Only the primary geometry has a complete placed floorplan. Other rows screen package rectangles and a retiled area inequality. The comparison does not exclude other topologies.

## Per-die area reconciliation

| Disjoint reservation | mm² |
| --- | ---: |
| Three PHYs and three memory controllers | 64.8000 |
| Two links and two adapters | 44.0000 |
| PCIe endpoint | 10.8000 |
| Boot, DMA, page walks and dispatch | 17.7800 |
| Clock and DFT | 9.4600 |
| Two additional power reserves | 3.5200 |
| Local routing and central NoC/power channels | 51.1104 |
| SRAM groups with clearance | 41.8441 |
| Matrix, vector and base control | 107.6775 |
| Added accumulator and feed reservations | 13.6176 |
| Spare inside 64 tiles | 21.9103 |
| **Placed, including tile spare** | **386.5200** |
| 0.30 mm seal | 24.8400 |
| Fragmented unassigned interior | 28.6400 |
| **Total** | **440.0000** |

The 16.4 × 14.4 mm array starts at local (2.9,2.7). Six 0.16 mm gaps and one 0.8 mm central channel on each axis leave eight tiles per axis. The Q0 cross occupies x = 10.7..11.5 and y = 9.5..10.3 across the array. Intersections are counted once. PG0 and PG1 are separate 0.8 × 2.2 mm power reservations near the south edge. PLL and DFT have 4.62 and 4.84 mm². No current limit or clock-tree result is implied. Local control and routing still consume the cell-utilization budget.

### Storage, feedback and logic

[sram.csv](sram.csv) and [banks.csv](banks.csv) reproduce R1 byte for byte. The model checks frozen R1 digests without requiring its files at runtime. Per core it places 128 RF, 32 shared, 16 L2, four tag, four instruction, four L1 and two panel banks. Each logical word has 64 payload bits plus eight trial check bits. Round 2% spare rows up independently per bank. Each die has 56 MiB of primary storage, 7 MiB auxiliary and 607,104,000 stored bits after checks and spares. At 85% bank packing, grouped footprints total 41.8441 mm². Every bank has a tile-local placement. Full expansion yields **48,640 rectangles**, all tested inside their respective groups. These children do not count twice in the area ledger.

[TSMC's N2 platform paper](https://research.tsmc.com/page/transistor-structure/59.html) reports a dense SRAM macro near 38 Mb/mm². [Chang et al.](https://research.tsmc.com/page/memory/4.html) report 38.1 Mb/mm² in a high-density research design. This study uses decimal Mb and applies trial fractions 0.24 to 2R1W RF, 0.45 to 1R1W shared, 0.75 to 1RW L2, 0.55 to tag/instruction/L1 and 0.40 to panel banks. The resulting shapes, rates and port configurations require validation by an actual compiler.

Each pipe has two alternating 16 × 16 FP32 local arrays. A00 and A01 serve M0, while A10 and A11 serve M1. These four 1 KiB regions are extra state outside the SRAM totals. Charging 32,768 bits at an assumed 3 µm²/bit gives 0.098304 mm² of cells, plus a separate 0.040 mm² FEED allocation for steering and control. Both use the same 65% placement utilization as base logic. They require 0.212775 mm² gross per tile. Wiring, multiway broadcasts, accumulator feedback, local protection and pipeline overhead still need physical implementation. A direct fresh stream still needs 512 bytes per paired issue against 16 bytes/tick of panel reads. R1's blocked alternative depends on a 128-byte RF broadcast, 256 bytes from all shared banks and overlapping output drains. This revision checks **space**, with no new timing or numerical claim.

At 300 µm² per MAC slot, 1,400 µm² per vector lane and 0.30 mm² of other base cells, demand including the new state and feed is 1.231904 mm². Subtract 0.653814 mm² of SRAM from a 2.8914 mm² tile. This leaves 2.237586 mm² for placed logic and margin. Minimum utilization is **55.055%**. The 65% trial permits 1.454431 mm² of cells, or 408.66 µm² per MAC slot if everything else stays fixed. The corresponding independent state-bit ceiling is 9.79 µm². These ceilings cannot be spent simultaneously. A 400 µm² MAC trial leaves 0.02727 mm², 450 µm² misses by 0.13027 mm², and 55% utilization misses by 0.00224 mm². [Core cases](sweep.csv) vary density, utilization, MAC cost, RF copies, routing gaps and state cost. **111 of 324** pass their area inequality.

## Reproduction and limits

Run from this directory using Python 3.10 or later, standard library only.

~~~text
python -B fit.py --check
python -B -m unittest discover -s . -v
python -B fit.py --expand-banks new-banks.csv
~~~

The first command regenerates every released model output in temporary storage and checks exact bytes. The second runs the independent rectangle comparisons, package spacing tests, bank and mask checks, capacity and endpoint reconciliation, sweep counts, failure injections and SVG parsing. The third is optional and exports all bank coordinates to an unused path. Running fit.py without options rebuilds outputs in this folder.

The study has no N2 PDK, legal IP abstracts, proven stack outlines, qualified 14 Gb/s channel, complete mapped netlist or production approval. Obtain those inputs, run placement and routing including clocks and test logic, route and extract all interface paths, then check timing, EM/IR, cooling, mechanical tolerances, DRC, LVS and yield. The external links establish only the cited SRAM reference.
