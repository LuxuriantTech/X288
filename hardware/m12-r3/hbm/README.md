# X288 M12 R3 | HBM frontage and planar routing

**Move the paired PHYs 50 µm toward each other and H2 150 µm toward HOST.** Move each matching controller by the same amount. This gives every 9 mm PHY another 0.30 mm of symmetric width capacity after reserving 0.20 mm at each end. The smallest modeled stack-field rim is 305 µm, just 5 µm above the trial limit. A supplier requiring fixed logic pin assignments would change the decision.

[Machine-readable comparison](results.json) · [Placement](geometry.py) · [Routing](routing.py) · [Tests](test_hbm.py)

![H2 end clearances and comparison of four H1 placements](comparison.svg)

## Choice of placement

The same 0.20 mm allowance applies to all four cases, including the original R2 locations. Residual width is the total additional width possible about fixed centres. The actual field remains 9.0 × 1.8 mm with a 9.0 × 0.6 mm controller. The additional capacity is a geometric sensitivity.

| Variant | Motion per die, H0 / H1 / H2 (µm) | H2 residual (µm) | Common residual (µm) | Minimum field rim (µm) | Corridor gap (µm) | Longest centre L1 (mm) |
|---|---:|---:|---:|---:|---:|---:|
| R2 fixed | 0 / 0 / 0 | 0 | 0 | 310 | 2,000 | 10.20 |
| H2 only | 0 / 0 / +150 | 300 | 200 | 310 | 2,000 | 10.20 |
| **Minimum motion** | **−50 / +50 / +150** | **300** | **300** | **305** | **1,900** | **10.25** |
| Full R2 recentering | −200 / +200 / +150 | 300 | 300 | 335 | 1,600 | 10.40 |

Signs describe Q0 local X for H0 and H1 and local Y for H2. Q1 reflects X, Q2 reflects Y and Q3 reflects both. The selected Q0 local centres in mm are (16.45, 18.8), (5.55, 18.8) and (1.2, 7.15). The A/B mask orientations and package outline stay as in R2. The 12 PHY movements sum to 1.00 mm across the module, versus 2.20 mm for full recentering. Controllers add the same motion again.

H2 fits between BOOT at 2.30 mm and HOST at 12.00 mm. The 9.70 mm opening minus 9.00 mm and both 0.20 mm reserves leaves 0.30 mm. Only the midpoint allows 0.15 mm of further growth per end. On the paired edge, the seal, corner exclusion, new reserve and half of this growth sum to 0.30 + 0.40 + 0.20 + 0.15 = 1.05 mm. Each original outer gap is 1.00 mm, so each PHY must move at least 0.05 mm inward. The resulting 1.90 mm central gap exceeds the required 0.60 + 2 × (0.20 + 0.15) = 1.30 mm. These individual lower bounds prove minimum total motion for 0.30 mm of common width capacity under these fixed-neighbour constraints. The code also searches integer micrometre shifts and rechecks the combined expanded rectangles.

Every variant checks 4,680 placed reservations, then all 4,680 with the end reserves and the indicated common growth. Rectangles can touch. There are zero overlaps, 12 matching PHY/controller pairs, four reciprocal die links, 24 reserved interfaces and 21 active interfaces. Only Q2 enables HOST. The 16 package bodies have a minimum gap of 1 mm and an interposer rim of 1 mm. All 66 corridor pairs clear. The selected corridors stay at least 450 µm from the other 14 bodies per route group across 168 checks.

## H1 pin assignment

All indices are zero-based. Each end has 200 columns and 40 rows on a 45 µm pitch. Enumerate contiguous runs of 160 signal columns leaving at least two unused columns at both ends. For logic and memory starts L and M, the memory field translates by −45 × (M − L) µm relative to the logic field along the local column axis. This aligns corresponding active columns. The minimum stack rim is 1,500 − |offset − 45 × (M − L)| µm, where offset is the signed separation of the logic and stack centres along that axis. Require at least 300 µm. Minimize the sum of changes to the two run starts from R2, then the memory index change, then maximize rim. The objective preserves pin indices before minimizing any field displacement.

| H1 case | Logic columns | Memory columns | Relative shift | Rim with R2 indices | Resulting rim |
|---|---:|---:|---:|---:|---:|
| R2 and H2 only | 20–179 | 38–197 | 18 | 310 µm | 310 µm |
| Minimum motion | 19–178 | 38–197 | 19 | 260 µm | 305 µm |
| Full recentering | 15–174 | 38–197 | 23 | 110 µm | 335 µm |

The selected H1 offset is 2,050 µm. At least 19 pitches are necessary. Keeping the original logic indices would leave only one outer memory column unused. Full recentering needs 23 pitches and fails even if the two-column reserve is waived while the logic map stays fixed. The selected solution reindexes 10,240 logic signal endpoints by one column each, versus five columns each for full recentering. H0 and H2 keep columns 20–179 on both sides. If the goal is confined to H2 and no pin reindexing is possible, the H2-only option retains 0.30 mm on H2 and 0.20 mm in common.

In package coordinates the selected H01 PHY centre moves from (−17.500, 19.800) to (−17.450, 19.800) mm. Its memory field moves from (−18.310, 28.000) to (−18.305, 28.000) mm. The stack body stays at (−19.500, 28.000) mm. H0 and H2 memory fields move by 50 and 150 µm per die. All 12 field movements sum to 820 µm.

## Route construction and limits

The four cases each assign 192,000 landing sites. Each end of a stack has 2,048 DQ, 512 auxiliary, 2,000 return, 2,000 power, 640 spare and 800 excluded locations. Only 30,720 signals are routed, with 61,440 endpoints and 92,160 rectilinear segments. The four trial signal layers carry 7,680 paths each.

For rank j from 0 to 15 the logic row is 4 + 2j. Memory reverses the order of pairs while retaining order within a pair. Each consecutive set of four ranks uses one layer and transverse offsets of −12, −19, +12 and +19 µm. Every three-segment connection is checked against the paired signals, containment and layer allocation. Branches join straight trunks with the same transverse coordinate at both ends. Every configuration has 15,360 paths of 8.089 mm and 15,360 of **8.283 mm**, a spread of 194 µm. The stack-centre L1 proxy changes because it measures to the body centre. The routed terminals stay aligned and retain their 8.2 mm normal field separation.

For each variant 46,080 same-column, same-layer route pairs are tested across all nine segment combinations. The centre spacing is at least 7 µm. Across columns the corresponding bound is 45 − 2 × 19 = 7 µm. With 3 µm traces this gives 4 µm edge clearance. Buried 10 µm via obstacles give at least 12 − (10 + 3) / 2 = 5.5 µm trace clearance. Surface 24 µm pads have a separate 21 µm gap. The trial spacing requirement is 3 µm. A 16 µm buried obstacle reduces the trace clearance to 2.5 µm and fails. Three layers also fail the fixed four-track pattern.

**Tape-out remains blocked.** A supplier must confirm the stack outline, lane permutations, stack orientation, bump map, PHY and controller outlines and keep-outs. Interposer cross-section, pad capture, vias, antipads, density, tolerances, power delivery and return paths remain unresolved. Electrical delay, coupling, skew, simultaneous switching and thermal behaviour require extraction and validation. The 5 µm excess rim provides little tolerance. The study does not route HOST, die links or power, revise the R2 GDS or PCB, or qualify a process, package or operating rate.

## Hierarchical planning GDS

The [R3 interposer stream](X288-M12-R3-HBM.gds) contains the **minimum-motion** placement only. [stream.json](stream.json) records the file digest, layer counts, signal dimensions and readback results. The top cell is `X288_M12_R3_HBM_PLAN`. Its origin is the interposer centre, with north along positive Y and a 1 nm database unit. All datatypes are zero.

| Layer | Contents | Expanded shapes |
|---|---|---:|
| 201 | Interposer boundary | 1 |
| 202 / 203 | Logic dies / memory bodies | 4 / 12 |
| 204 / 205 | Moved PHYs / controllers | 12 / 12 |
| 206 / 207 | Stack landing fields / full corridors | 12 / 12 |
| 208 / 209 | 200 µm end reserves on PHYs / controllers | 24 / 24 |
| 211–214 | Four trial signal layers with 3 µm flush-ended paths | 7,680 each |
| 221 / 222 | Data / auxiliary land bounds | 49,152 / 12,288 |
| 223 / 224 | Return / power land bounds | 48,000 / 48,000 |
| 225 / 226 | Spare / excluded site bounds | 15,360 / 19,200 |

The four reusable cells contain a signal column and three landing column patterns. The top cell places 180 arrays with the required translations and orientations. This expands 249 stored shapes to 222,833 shapes. The 24 × 24 µm squares indicate bounding boxes for pad sites, including unused positions. A signal path begins and ends at the assigned centres on its own abstract layer. The CSV export identifies each net. There is no vertical connection, actual pad shape, production layer mapping, via fabrication geometry or return routing in this stream. These independently generated planning layers do not modify any R2 GDS or carrier design.

[stream.py](stream.py) reopens the file in KLayout and recursively transforms every instance. It compares all rectangles, site classes and centres with the scalar model. Each signal must match its expected layer, four vertices, width, end extensions and terminal positions. All 61,440 signal sites must be consumed exactly once. Native KLayout region checks on each signal layer find 7,680 separate regions, zero width markers below 3 µm and zero gap markers below 4 µm. Raising the test threshold to 4.001 µm yields 5,748 edge pairs per layer, confirming the 4 µm minimum on this grid. These are geometric measurements on the trial paths. No process design-rule deck or electrical connectivity extraction is applied.

The standard-library audit verifies the stored stream digest and cross-checks the metadata. For full geometry verification use the KLayout Python module, tested with version 0.30.14. Run the first command for readback alone. The second also perturbs a controller, a site, a path location and a path width by 1 nm in temporary copies and requires independent rejection of each. The third rebuilds the artifacts after checking a candidate stream. Timestamps are disabled.

~~~sh
python -B stream.py --read-gds
python -B stream.py --read-gds --negative-tests
python -B stream.py --write-gds
~~~

## Reproduce

Run the following model and digest checks from this directory using Python 3.10 or later and its standard library.

~~~sh
python -B -S audit.py
python -B -S audit.py --expand primary-map
python -B -S audit.py --variant recentered --expand full-recenter-map
~~~

The first command recomputes all cases, compares the JSON and SVG with disk, checks R2 expanded CSV digests, independently parses the primary route and site export in a temporary directory, and runs negative controls. The optional export commands require fresh directories. Each contains the complete R2-compatible routes.csv and sites.csv in package µm. Use `--write` to regenerate the two compact artifacts.

The [input subset](r2/) derives from LuxuriantTech and X288 contributors, [M12 R2 hardware study](https://github.com/LuxuriantTech/X288/tree/43c224c29780756061ff6a704ec687be9d065a23/hardware/m12-r2), copyright 2027. The package and interface rows come from die/, stack results from escape/, and the shared template from die/floorplan.csv. [extract_r2.py](extract_r2.py) verifies all four reflected placements against this template at 1 nm precision. The R2 routing convention comes from escape/escape.py. The optional command `python -B -S extract_r2.py PATH_TO_M12_R2` checks the subset against a local R2 study. The GDS reader is the only check requiring an external Python package.
