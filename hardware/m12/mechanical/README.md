# X288 M12 | Integrated mechanical study

[Open the STEP assembly](M12-integrated.step) · [Dimensions by reference](envelopes.csv) · [Readback and clearance results](assembly.json) · [Rebuild script](assembly.py)

**Concept geometry only. Do not manufacture, connect or energize.** This model places the revised board, package and a proposed rear cooling envelope in one coordinate system. The assembled height is **29.1 mm before fittings, fasteners, insulation, tolerances or service clearance**. A tray offering only 10 mm below the PCB would fall short by 2.4 mm.

The STEP file contains one assembly with 11 named groups and 385 solid bodies. Hide **Thermal** and **Interface** in a STEP assembly viewer to expose the four compute dies and twelve memory stacks. Hide **Carrier** to inspect alignment with the sixteen backside converters. Colours identify groups only.

## What the model uses

- The [PCB placement generator](../board/layout.py) provides all 331 electrical references, including 315 front and 16 rear positions. Its body rectangles and eight fixing locations feed this model directly. The PCB is a solid slab measuring 180 × 240 × 3.2 mm with the eight circular through-cutouts. Copper, vias and individual solder joints are omitted. The script does not read the finished KiCad file.
- The [M12 package reservations](../die/M12-zones.csv) supply only the stack from the U1 standoff to the upper plate. The script checks them against the original memory study when present. Its obsolete side regulators, connector rectangles and clearance blocks are excluded. The 100 × 100 mm U1 envelope is represented by its constituent parts, avoiding a duplicate block around the dies.
- The datum is the middle of the bare PCB's bottom face. Positive X is east, positive Y north and positive Z towards the processor. The generator's Y coordinate changes sign once. Rear positions stay in the same top-view coordinates. All dimensions below are in millimetres. Every body height is an allocation pending supplier drawings.

| Element | Plan or allocation | Z interval |
|---|---|---|
| Upper plate | 108 × 108 | 8.7 to 16.7 |
| Sixteen upper thermal interfaces | 0.30 thick | 8.4 to 8.7 |
| Four compute dies and twelve HBM stacks | 20 × 20 or 12 × 12 per site | 7.4 to 8.4 |
| Interposer and joint | 70 × 70 | 6.7 to 7.4 |
| Substrate and mounting allowance | 100 × 100 | 3.2 to 6.7 |
| PCB | 180 × 240 | 0 to 3.2 |
| Sixteen backside converters | 21.38 × 21.38 on 22.5 pitch | −6 to 0 |
| Sixteen lower thermal interfaces | 0.40 thick | −6.4 to −6 |
| Lower cooling reservation | 96 × 96 | −12.4 to −6.4 |

Other front bodies rise from Z = 3.2. The entry and intermediate bus use 10 mm, host and peer connectors 9 mm, main protection 8 mm, debug 7 mm, service and supervision 6 mm, boot and bulk capacitors 2 mm, pull-ups 0.8 mm and series capacitors 0.4 mm. The assumed front and rear thermal contacts are flat and perfectly aligned. No supplier has accepted these values.

## What changed after the first spacing check

The first placement cleared nominal bodies. Growing every component outline by an illustrative 0.20 mm on each edge produced 34 conflicting pairs. The revised capacitor centres move from ±0.37 to ±0.45 mm around their pair centre. The pull-up pitch increases from 1.55 to 1.68 mm. The [initial sample](initial-spacing.csv) retains the original 59 affected rectangles for comparison. Only the revised assembly is exported.

| Same-face body check | Initial gap | Revised gap | Initial conflicts after growth | Revised conflicts after growth |
|---|---:|---:|---:|---:|
| 48 series capacitors | 0.34 | 0.50 | 24 | 0 |
| 11 pull-ups | 0.37 | 0.50 | 10 | 0 |

The revised full-board test finds no collisions at this assumed growth. The smallest nominal component gap is 0.50 mm. Two adjacent edges growing by 0.20 mm each leave only 0.10 mm at the tightest location. This is a geometric sensitivity, with no implied assembly tolerance, creepage, rework or pick-and-place approval.

## Fit and cooling limits

- All 73,920 solid pairs were checked for positive-volume intersection. None overlapped. A separate test checks 414 intended face contacts in the upper and lower stacks and at both board faces. The smallest nominal die gap is 1.00 mm. The nearest other front component sits 2.575 mm outside the upper plate in plan.
- Four 4.2 mm holes lie at (±82, ±112), and four 3.2 mm holes at (±64, ±61). A hypothetical 10 mm diameter hardware cylinder was checked through the full assembly height at every centre. The tightest clearance to a non-board body is 3.32 mm beside J5. The cylinders represent inspection space and do not appear as material. The real screw heads, tool access, fastener loads and chassis attachment remain open.
- Adjacent rear converters have 1.12 mm between bodies. The lower plate extends 3.56 mm beyond their outer edges. There is no allowance for an extra continuous backing plate through these components. Resolve stiffness, clamp reaction, tubing and rear service space together.
- In the [electrical stretch scenario](../engineering/README.md), the top group carries 1,047.06 W, rear conversion dissipates 118.71 W and another 69.77 W remains elsewhere. The slab positions only reserve space. No flow path, pressure rating or temperature performance is represented. Verify package coplanarity, stack height spread, contact pressure, board bow and cooling on both faces before accepting the vertical architecture.

The source geometry uses axis-aligned boxes, apart from the drilled PCB. Pairwise interval checks therefore capture the occupied box volumes, with independent checks keeping parts clear of all bores. The analysis excludes mating plugs, cable bends, manufacturing variations, plate internals, substrate routing, deformation, cooling fittings and chassis obstructions.

## Reproduce the checks

Use Python 3.10 or later with compatible wheels for the pinned Open CASCADE bindings. Run from this directory. The script reads sibling board, die and engineering files by relative path, so the complete M12 directory must stay together.

~~~sh
python -m pip install cadquery-ocp-novtk==7.9.3.1.1
python -B assembly.py --check
~~~

The check reads the distributed STEP, compares its saved SHA-256, verifies product names, checks all solid bounds and volumes and recovers the centre and diameter of each cylindrical bore. It also recomputes the CSV and JSON from the current input files. Run the following separately in a working copy to rebuild the three outputs.

~~~sh
python -B assembly.py
python -B assembly.py --check
~~~

The STEP header uses a fixed archival timestamp. Open CASCADE can emit presentation colour records in different orders across runs. Rebuilding can therefore change the file hash even when all geometry checks agree. A rebuild refreshes the matching hash in the local results. Keep the original STEP and its results together when comparing revisions.
