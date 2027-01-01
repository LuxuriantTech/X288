# X288 M12 R2 | Package and top thermal contact study

[Monochrome STEP assembly](M12-R2-package.step) · [Body coordinates](bodies.csv) · [R1 contact comparison](coverage.csv) · [Audit results](results.json)

**The R2 layout requires eight revised thermal contacts and a wider interposer joint.** The previous 70 × 70 mm interposer would leave the outer edges of H02, H05, H08 and H11 unsupported by 1 mm. The new 74 × 70 mm interposer and matching joint restore a nominal 1 mm minimum rim. The smallest gap between adjacent die or stack envelopes is also 1 mm.

The [R2 package table](../die/package.csv) controls placement. The STEP is package-only. Hide **Plate** and **TIM** in the assembly tree to see the four compute dies and twelve memory stacks. Coordinates use the R1 board datum, with north positive Y and the PCB top at Z = 3.2 mm. The PCB, rear converters and their cooling are outside the file. The R1 carrier is unchanged. Contact fit says nothing about electrical compatibility or package routing.

| Allocation | Size in mm | Z in mm |
|---|---|---|
| Standoff envelope | 100 × 100 | 3.2 to 4.1 |
| Substrate | 100 × 100 | 4.1 to 6.7 |
| Interposer joint | 74 × 70 | 6.7 to 6.9 |
| Interposer | 74 × 70 | 6.9 to 7.4 |
| Four compute dies and twelve stacks | 22 × 20 or 12 × 12 | 7.4 to 8.4 |
| Sixteen thermal interfaces | One per site, nominal full-face contact | 8.4 to 8.7 |
| Upper plate envelope | 108 × 108 | 8.7 to 16.7 |

### Coverage comparison

The script intersects each R1 thermal interface rectangle with its corresponding R2 die or stack. R1 contact geometry is encoded in the generator and cross-checked against the earlier assembly CSV when available. Translating only the plate would leave the local mismatch unresolved.

| Group | R1 overlap per site | R2 contact per site | Change |
|---|---:|---:|---|
| Four compute dies | 400 mm² | 440 mm² | Widen each interface by 2 mm and move its centre 1 mm outward along X |
| Four lateral stacks | 120 mm² | 144 mm² | Shift each interface 2 mm outward along X |
| Eight remaining stacks | 144 mm² | 144 mm² | Keep their original boundaries |

The old pattern covers 3,232 of 3,488 mm², leaving 256 mm² uncovered. The revised rectangles cover all nominal faces. The nearest contact edge is 18 mm inside the projected plate boundary. These perfect, flat interfaces are geometric placeholders. Supplier tolerances, material thickness under load, joint compliance, stack height, warpage, clamp pressure, heat spreading, fluid paths and cooling performance remain open. No individual bumps, adhesive fillets, fittings, fasteners, electrical layers or production surfaces are represented. Do not fabricate or energize from these models.

### Reproduce

Run from this directory with Python 3.10 or later. These standard-library checks evaluate all 666 pairs of boxes, 51 intended face contacts and the saved STEP digest after normalizing line endings. Six regression tests include deliberate overlaps, incomplete contact, loss of contact and a grayscale check.

~~~sh
python -B package.py --check
python -B -m unittest -v test_package
~~~

For an independent live CAD readback install the pinned Open CASCADE bindings. The importer validates one assembly root, seven named groups, 37 named solids, their bounding boxes and volumes.

~~~sh
python -m pip install cadquery-ocp-novtk==7.9.3.1.1
python -B package.py --read-step
~~~

Run **python -B package.py --build** in a working copy to rebuild the STEP and reports. The exporter uses a fixed archival timestamp. Presentation records may reorder on another run, changing the digest even if geometry is identical. The standard-library check verifies the recorded file identity and arithmetic. Use the independent importer for a fresh CAD validation.
