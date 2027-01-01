# X288 M12 R2 | HBM interposer escape

**Use the 18-column remap as the primary geometry trial.** Four hypothetical signal layers carry 30,720 complete planar signal paths between 24 landing fields. All twelve private corridors clear one another. The tightest trace gap is 4 µm against a 3 µm trial rule. This is a geometric construction for a freely assignable pinout. There is no supplier bump map, approved interposer process or electrical sign-off.

[Per-stack results](stacks.csv) · [Full checks and comparison](results.json) · [Generator](escape.py) · [Tests](test_escape.py)

![Twelve HBM corridors and a four-track escape detail](escape.svg)

## What is assigned

The generator compares every port with [interface centres](../die/interfaces.csv), [PHY rectangles](../die/floorplan.csv) and [package bounds](../die/package.csv). Coordinates are in micrometres from the interposer centre, with north positive Y. Each 22 × 20 mm compute die owns two north or south ports and one lateral port. Q2 owns the host interface. Host, inter-die links and power distribution are outside this routing trial.

Each PHY and its matching stack carry a 200 × 40 grid on 45 µm pitch in a 9 × 1.8 mm window. The outer centres sit half a pitch inside the boundary. All site assignments and lane names are invented for this experiment. Each grid has these 8,000 entries.

| Class | Sites per end | Rule |
|---|---:|---|
| DQ | 2,048 | 32 groups of four columns with 16 lanes each |
| Auxiliary | 512 | One more column per group, with 16 trial non-data signals |
| Return | 2,000 | Rows congruent to 1 modulo 4 |
| Power | 2,000 | Rows congruent to 3 modulo 4 |
| Spare | 640 | Four remaining even rows in the active columns |
| Excluded | 800 | Even rows in the 40 inactive columns |

Rows run inward from the facing edge at each field. Active logic columns are 20 through 179 inclusive. The H0 and H2 destinations keep those indices. H1 uses memory columns **38 through 197**. The first active column in each group carries DQ 0–15, then 16–31, 32–47 and 48–63. The fifth carries AUX 0–15. Groups 0–31 remain local to one stack. This uniform auxiliary split does not establish a viable clock, strobe, address, repair or test interface.

### Why the H1 field moved

H1 stack centres are 2 mm farther out along the edge than their logic PHYs. Merely aligning both field centres with the PHY would push the stack field 500 µm outside its 12 mm body. Shifting that field out by 18 pitches, or 810 µm, and adding 18 to the destination column index keeps every active trunk aligned. At H01 the logic centre is (−17.500, 19.800) mm and the memory field centre is (−18.310, 28.000) mm, relative to a stack centred at (−19.500, 28.000) mm. The three other H1 fields follow the mirrored geometry.

| H1 shift | Stack window rim | Unused columns beyond last signal | Result |
|---|---:|---:|---|
| 15 columns, previous | 175 µm | 5 | All planar paths fit. The rim misses a hypothetical 300 µm assembly allowance. |
| 18 columns, selected | 310 µm | 2 | All planar paths fit. The rim has 10 µm beyond that trial allowance. |
| 20 columns, count only | 400 µm | 0 | No remaining outer column for reassignment. |

The old and new assignments are both evaluated across all twelve stacks. The 300 µm stack allowance is an explicit sensitivity, independent of the logic seal. No actual stack keep-out is available. The eight other stack windows have a 1.5 mm rim.

## Routing construction and limits

Each of 160 active columns carries 16 signals. For rank j from 0 through 15, the source row is 4 + 2j. Layer 1 + floor(j/4) receives four tracks. The transverse offsets in order are −12, −19, +12 and +19 µm. A short right-angle fanout joins each via centre to a straight trunk, followed by a matching fan-in. The receiving rank is 14 − 2 floor(j/2) + (j mod 2). Reversing pairs while preserving their internal order lets a deeper signal pass outside a shallower one. Swapping the two offsets deliberately in the negative test creates an intersection.

Every layer carries 640 signals per stack, or 7,680 across the module. Each stack has 1,280 paths of 8.089 mm and 1,280 of 8.283 mm. The **194 µm spread** excludes vias and all electrical effects. It is not a timing or length-matching result. There are 92,160 planar segments, 61,440 signal endpoints and 192,000 total site assignments. No conductor changes signal layer between endpoints.

- Surface lands use a trial 24 µm diameter. Buried routing sees a separate 10 µm diameter obstacle at every grid point, even spares and exclusions. These assumptions require a real cross-section with different pad and via capture dimensions. The 21 µm surface pad gap and 5.5 µm minimum buried trace-to-via edge bound apply on different levels.
- For each layer and column the checker evaluates all six net pairs, comparing all nine rectilinear segment combinations by Euclidean distance. The 46,080 local pair checks give at least 7 µm centre separation. Across adjacent columns the lower bound is 45 − 2 × 19 = 7 µm. With 3 µm lines this leaves 4 µm edge clearance. The same bound protects non-adjacent columns. The span of every route is contained in its own corridor.
- Other sites in the same column lie at least 45 µm from an endpoint stub. A trunk lies at least 12 µm from its column axis. Other columns are at least 26 µm from any segment. The owner's own via is the intended termination. The tests independently enumerate nearby obstructions for all four layers in two neighbouring columns. All 66 corridor pairs are disjoint, with at least 2 mm separating their rectangles.
- The [die study](../die/interfaces.csv) tests a single edge cut. Its three-layer count does not assign individual pins to tracks. Restricting excursions to 19 µm, each side starts at least half the via diameter plus half the trace width plus the trial gap from the column axis. At the selected dimensions only two tracks per side fit. Three layers therefore carry at most 1,920 signals in these 160 columns, a deficit of 640 per stack. Four layers are fully occupied for this pattern. Other geometries may differ.
- Increasing the via diameter to 16 µm violates the fixed offsets by 0.5 µm even though a count-only repacking bound still fits. A 20 µm via or a 5 µm required gap cuts that bound to 1,280. A 4 µm line or 4 µm gap consumes the nominal spacing margin. No extra shielding, redundant signals or tuning meanders have been allocated.

The next decision requires actual bump maps and permitted lane permutations, power and return planes, pad captures and antipads, through-layer access, fabrication tolerances, stack orientation, density rules, coupling, impedance, propagation delay, length bounds and simultaneous switching analysis. A supplier requiring fixed column order or larger via captures can invalidate every path here. Four signal layers do not define the complete interposer stack-up. No PCB routing, substrate escape or HBM operating rate is qualified by this exercise.

## Reproduce

Run from this directory with standard-library Python 3.10 or later. Keep the sibling die files alongside it.

~~~sh
python -B escape.py --check
python -B -m unittest -v test_escape
python -B escape.py --expand full-map
~~~

The last command requires a new directory. It emits routes.csv with both endpoint indices, layer, four XY vertices and path length, plus sites.csv with every grid position and assignment. Match the signal entries on stack, channel, class and lane. Only the compact summary files are shipped. Running without flags regenerates the JSON, CSV and SVG.
