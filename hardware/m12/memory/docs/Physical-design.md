# Physical design and release gates

The two [STEP assemblies](../mechanical/) contain named, editable reservation solids. The model origin is the centre of the PCB on its bottom surface. Units are millimetres. North is +Y. Height is measured along +Z. The thermal and mechanical interfaces still need stack-up and tolerance drawings. No fabrication data, ball map, copper routing, pressure rating or power-up procedure is released.

## Package and board

| Element | M12 | M20 | What fixes the next revision |
| --- | --- | --- | --- |
| Common carrier envelope | 180 × 240 | 180 × 240 | Rack rails, retention and manifold |
| Substrate envelope | 100 × 100 | 124 × 132 | BGA escape and substrate supplier |
| Interconnect reservation | 70 × 70 | 84 × 96 | Qualified interposer or local bridge rules |
| Four logic dies | 20 × 20 each | 25 × 31 each | PDK area, aspect ratio, reticle and yield |
| Memory sites | 12 sites of 12 × 12 | 20 sites of 12 × 12 | Vendor outline, microbump pitch, orientation and test |
| Cold plate envelope | 108 × 108 | 132 × 140 | Contact pressure, flow, seals, service clearance |
| Lateral gap to regulator zones | 14 | 2 | Worst-case assembly tolerance |
| Package top including plate | 16.7 above PCB bottom | 16.7 above PCB bottom | Excludes fittings, load frame and backplate |

M12 and M20 have **different silicon floorplans and different carriers** within a common mechanical outline. M20 cannot be made by soldering eight more stacks to M12. The two memory types on M12 also need separate interface qualification. Taller stacks can change stress, lid height and heat transfer even at the same XY outline.

Q0 is northwest, Q1 northeast, Q2 southwest and Q3 southeast. H00 is near the north centre of Q0. For M20 the next stack on its north edge is H01, then H02 through H04 follow its west edge from the centre outward. Each quadrant owns consecutive stack numbers. The facing inner edges carry die links. Allocate two handed physical layouts, A for Q0/Q3 and B for Q1/Q2, with 180-degree rotations. Do not silently assume that a manufactured die can be mirrored. Consider one rotatable square die only after redesigning the pad ring.

Each stack needs a controller, training engine and physical interface on its owning logic die. North or south edge room per interface is at most 10 mm on M12 and 12.5 mm on M20. M20 has 10.33 mm per interface on the long outside edge. These are averages before guard rings, corner keep-outs, power bumps and lane escape. They are **not verified PHY lengths**. Obtain the actual macro outline, allowable orientation, bump maps, skew and maximum routed distance before freezing the die. A separate I/O chiplet could ease pad placement but would need a new bandwidth and energy budget.

### Projection onto the old board

The archived [P06 carrier](https://github.com/LuxuriantTech/X288/tree/v2.5.0/hardware/p06) is a 128 × 200 mm, 20-copper-layer study. U1 reserves a 96 × 96 mm package. Its 461 electronic references and eight mounting positions total 469 footprints. [The projection test](../mechanical/check_p06.py) reads the saved board and places each proposed substrate at U1's original centre of (104, 135) in KiCad coordinates.

The old envelope contains no other top-side footprint origins. The 100 × 100 mm M12 case also contains none, yet needs a new package pinout and electrical layout. M20 leaves only 2 mm at each side of the old board and covers 47 other top-side origins including four mounts. [The list](../mechanical/P06-projection.json) counts origins strictly inside the rectangle. It cannot certify clearances, underside placement, keep-outs, pad geometry or routing. The old candidate connector, protection path and regulator height remain unresolved.

### Stack-up and routing rules to obtain

- Compute logic targets TSMC N2. DRAM cells and the HBM logic base are manufactured on supplier-specific processes. They are separate silicon. The stack is mounted beside the compute dies on an advanced package. A dense interposer or local bridges carry the wide data paths. The motherboard carries power and host or scale-up links.
- A 2.5D packaging service in the CoWoS class is a candidate. The published 20-stack example is a 2028 roadmap, not a quoted build slot. Interposer area alone cannot prove manufacturability. Check stitching, reference planes, redistribution density, package warpage, thermal expansion and assembly yield.
- Reserve a new board stack-up after an impedance and current-return study. Specify the impedance profile, via fields, connector launch, reference-plane transitions and differential loss budget with the fabricator. Do not copy the 20 layers or assume a fixed layer count is sufficient.
- Request HBM test access, repair flow, row retirement, error reporting and host-readable ECC counters. Validate the complete controller and PHY combination at temperature and process corners. An advertised pin speed is only one part of that path.
- Start with a passive interconnect test coupon and mechanical heater mock-up. Obtain supplier-qualified power, connector, protection and cooling designs before considering an energized prototype. P06 and the present envelopes have no such approval.

## Power, energy and cost sensitivity

For a rack limited to 120 kW with 72 devices, an assumed 25% allocation for everything else leaves **1,250 W per module**. The reserve is a design input. At a hypothetical 1 pJ per transferred data bit and full 14 Gb/s line activity, memory-related dynamic energy alone would imply 344.064 W for M12 or 573.44 W for M20. Doubling that coefficient doubles the power. The coefficient is unknown. Use a single inclusive definition of energy per bit to avoid charging PHY energy twice. DRAM refresh, clocks, static losses, conversion losses, compute, fabric and cooling require separate accounting.

At the same assumed 1 pJ/bit, subtracting 573.44 W from 1,250 W leaves 676.56 W for everything else on the module. This is a feasibility question, not a rated supply or a measured TDP. The 48 V entry describes a candidate rack interface only. Protection, isolation, inrush, monitoring, connector temperature and shutdown behavior need professional electrical review and instrumented fault tests.

For independent stack-attachment success of 99% with no repair, the assembly survival factor for these sites alone is 0.99 raised to the stack count. It is about 88.64% for 12 and 81.79% for 20. This illustration excludes all other defects. Compare quotes per good module after known-good-die screening, interposer test, repair, package test and burn-in. Twenty equal-priced stacks cost 66.7% more than twelve before assembly. No quoted cost reduction, 120 kW compliance or server ranking is established.

## From design to first article

| Gate | Required exit evidence | Present status |
| --- | --- | --- |
| G0 · Architecture | Workloads, topology, units and acceptance criteria | Documented target with unresolved constraints |
| G1 · Supply and IP | Foundry agreement, PDK, cell libraries, SRAM compilers, hard PHYs, stack drawings and supplier quotes | Open |
| G2 · Functional coverage | Full ISA, compiler, all arithmetic formats, DMA, MMU, coherency, model execution, formal checks and coverage closure | Small controller and integer path only |
| G3 · Physical implementation | Floorplan, place and route, timing at corners, DFT, power integrity, EM, thermal and physical verification, DRC and LVS | Mechanical and address studies only |
| G4 · Package | Bump and ball map, escape, bridge and substrate routing, interconnect coupon, thermal cycling, flatness, reliability | Open |
| G5 · Board | Qualified BOM, schematic, routed stack-up, PCIe channel model, sequencing, protection, manufacturability review | Old P06 unavailable for reuse as-is |
| G6 · Silicon | Mask approval, wafer fabrication, wafer probe, known-good dies, package assembly and final test | No tape-out |
| G7 · System | Monitored bring-up, HBM training and fault injection, power and thermal tests, reproducible model training and inference | No hardware measurements |

The next physical decision is whether three HBM4E interfaces, two die links, SRAM and compute can close inside a single M12 die. Request the hard-IP abstracts and perform a floorplan with one complete quadrant. If the edge budget fails, enlarge the die, change the package or reduce stack count before starting board routing.

