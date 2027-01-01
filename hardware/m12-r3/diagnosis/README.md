# Why the R2 hold repair crowded the response logic

The R2 corrected route has **6,638 router markers**. Of these, 4,918 cite a direct connection from one hold buffer to a single other hold buffer. Among the 6,183 hold buffers placed inside the marker envelope, 5,741 drive just one load. The first placement experiment should make space along these chains and in the surrounding response logic. Reducing the fanout cap alone would leave most of the implicated links unchanged.

[Recomputed observations](results.json) · [Analysis code](audit.py) · [Synthetic checks](test_audit.py)

## What changed in R2

Both columns use the same physical rectangle, from (36.335, 106.412) to (56.359, 116.856) µm. It encloses every marker box in the corrected route. Selecting this rectangle after observing the failures makes it useful for diagnosis but unsuitable as an unbiased prediction of where the next design will fail.

| Measurement | Chiplet, 1 ns | Corrected, 3.5 ns |
| --- | ---: | ---: |
| Die area occupied by cells | 31.7823% | 33.4058% |
| Densest complete 5 × 5 µm tile, anywhere on die | 44.8375% | 99.1377% |
| Area occupied by cells in the rectangle | 37.5981% | 88.7440% |
| Area occupied by hold buffers in the rectangle | 1.1930% | 53.0880% |
| Cell origins in the rectangle | 2,482 | 8,538 |
| Hold buffer origins in the rectangle | 135 | 6,183 |
| Abutting hold buffer pairs in the rectangle | 9 | 4,556 |
| Maximum upstream hold count at a local hold buffer | 22 | 32 |
| Final router markers | 0 | 6,638 |
| Estimated minimum slack | −213.048 ps | +5.080 ps |
| Extracted minimum slack | −214.982 ps | −6.382 ps |
| Extracted failing minimum-delay endpoints | 2,738 | 6 |

The corrected layout's most crowded complete tile starts at (45, 110) µm. The adjacent tile at (40, 110) µm reaches 98.8186% occupancy and contains the most marker centers, 2,299. M2 and M3 account for 4,863 markers across the layout. The rule breakdown includes 3,166 end-of-line keep-outs, 1,649 corner-spacing markers and 1,281 shorts. This pattern warrants a lower-metal access check. The measurements do not identify which pin access points were legal or establish that a specific buffer caused a specific violation.

### Which paths share the space?

Starting at the 192 response-data inputs and following combinational logic up to the first register reaches 6,180 of the 6,183 local hold buffers. Looking upstream through buffers alone gives a more specific breakdown. Of the local hold buffers, 2,476 trace directly to response-data inputs, 2,131 to OAI21 outputs and 781 to AOI22 outputs. Moving just the input buffers would miss the downstream logic.

| A marker cites at least one of these sources | Markers |
| --- | ---: |
| A response-reachable combinational instance or a net driven from that logic or a response input | 6,559 |
| A hold buffer or a net with a hold buffer terminal | 6,482 |
| A hold-driven net | 6,088 |
| A single-load hold-to-hold link | 4,918 |
| A net driving at least five loads | 960 |
| A net driving at least 50 loads | 640 |

Each row counts a marker at most once. Rows overlap. Nine of the ten most frequently cited individual nets drive 50 loads each, led by `net16614` with 74 markers. These distribution nets deserve a separate check if spacing leaves a residual cluster. Multiple markers can arise from related geometry.

### Timing still needs an independent check

The first route's worst extracted hold path starts at `rsp_rdata[189]` and ends at `_214935_`. After repair the worst path runs from register `_187792_` to register `_187776_`. It contains no named hold buffer. The reported capture clock arrives 29.637 ps after the launch clock (283.227 versus 253.590 ps). Correcting input delays alone would not target this register pair. The extracted times on the marked layout remain diagnostic.

For a controlled comparison, keep the same external timing window and start from the corrected placement. Space the hold chains, legalize, and check congestion, marker sources, both extracted slack directions and failing endpoint counts again. Inspect the densest tiles across the entire die because the cluster can move. Record any further timing repair separately. A pipelined implementation with a new interface or different logic is a separate design point.

## Reproduce the measurements

Run from the M12 R3 root with Python 3.10 or later. These commands use only the standard library and read archived files. The first command recomputes both R2 rows and compares them with the stored JSON. The second runs the synthetic fixtures, including malformed input, loop, double-driver, overlap and unknown-source cases.

```text
python -B -S diagnosis/audit.py
python -B -S diagnosis/test_audit.py
```

The R2 source must be in `../m12-r2/physical` or `../X288-M12-R2/physical`. The two branches are `chiplet` and `corrected`. Each uses `routed.def.gz`, `route.drc`, `classes.txt`, `extraction.txt` and `extracted.rpt`, plus the shared R2 `cells.json`. Use `--write` only when intentionally refreshing the stored R2 results.

To inspect a candidate, substitute its actual paths. Omit `--output` to print JSON. Omit `--drc` for a placement-only or global-routing snapshot. Missing marker evidence produces `null`, while an empty supplied report produces a count of zero. Candidate inspection does not read timing reports.

```text
python -B -S diagnosis/audit.py --inspect physical/control/routed.def.gz --drc physical/control/route.drc --output diagnosis/control.json
python -B -S diagnosis/audit.py --inspect physical/engine/routed.def.gz --drc physical/engine/route.drc --output diagnosis/engine.json
```

Candidate inspection accepts plain DEF and gzip. It defaults to R3 `physical/cells.json`. Override with `--sizes` for a matching GT2 dimensions table. The default R2 comparison does not regenerate or verify separately saved candidate JSON.

## Measurement definitions and limits

- The parser targets flat OpenROAD DEFs with 2,000 database units per µm, GT2 cells of one or two 288-unit rows and signal drivers on Y, Q or an input port. It checks declared section counts, component extents, row overlap, known terminals and unique drivers per net. This is a focused reader for the archived writer format.
- Area is the sum of clipped cell rectangles divided by the geometric area of the die, window or tile. Die occupancy includes the border. Origin counts include both window edges. An abutting pair shares a horizontal row with zero lateral gap and both origins in the requested region. The 5 µm grid starts at the die origin. Density rankings exclude partial edge tiles. Marker coordinates use box centers. The reference-window fields are null when the full rectangle does not fit.
- Names starting with `hold` must denote non-inverting buffer cells. Fanout counts all load terminals, including output ports. Depth counts hold buffers up to and including the queried buffer, crossing other non-inverting buffers and stopping at the first port or non-buffer output. The upstream path may leave the rectangle. Histograms count buffer instances, so a single long chain contributes multiple entries. Response reachability is structural and stops at D flip-flops. It makes no claim about logical sensitization.
- Both R2 variants have the same digest over 292,819 named sink connections after bypassing non-inverting buffers. The SHA-256 input comprises sorted non-buffer instance names and masters, sorted port names and directions, then sorted sink terminals with their upstream drivers. It excludes buffer-only loads, physical routing and delays. Matching digests check that named connectivity is retained under this projection. They cannot establish functional equivalence, physical connectivity or manufacturing readiness.
- Timing values are read from archived reports. The audit cross-checks both extracted worst paths against the slack summary. It does not rerun routing, extraction or timing analysis. A clean marker report applies only to the router checks actually implemented and enabled.
