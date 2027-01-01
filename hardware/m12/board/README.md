# M12 R1 carrier

**Do not manufacture, connect or energize.** This new design routes an internal interface model. Its passive symbols document terminal assignments. The power blocks, connector bodies and U1 contacts have no validated device implementation. A zero rule count cannot certify a functional circuit.

[KiCad project](kicad/M12.kicad_pro) · [Schematic](kicad/M12.kicad_sch) · [Filled PCB](kicad/M12.kicad_pcb) · [Components](kicad/components.csv) · [Pin map](kicad/pins.csv) · [Serial paths](kicad/paths.csv) · [Explorer](../Explore-M12.html)

## Physical definition

R1 replaces the layout of the 128 × 200 mm P06 carrier in this study. It occupies 180 × 240 mm. Its 100 × 100 mm module supports the four dies and twelve memory stacks in the [package study](../die/README.md). HBM signals stay inside the package. The drawn board has 331 electrical references, 180 nets and 7,335 contact assignments. The component CSV describes abstractions and reservations. It cannot be used as a procurement list.

- The CSV origin is the centre of the PCB with positive X east and positive Y south. KiCad adds (110, 145) mm. Coordinates for rear pads are still given in a top view. The [STEP assembly](../mechanical/README.md) reverses Y to keep a right-handed coordinate system with Z up.
- The KiCad file includes four 4.2 mm and four 3.2 mm mechanical cutouts. A 108 mm square upper cold plate covers U1. A separate 96 mm square envelope serves the rear. Check pressure, flatness, bow, isolation, fittings and leakage before accepting either.
- The 24-layer allocation uses 35 µm copper as an input to a 3.2 mm trial stack. Nominal dielectric constants, loss and thicknesses are placeholders. Obtain a fabricator stack, field-solve impedances and check drilling, plating, lamination, residual copper balance, warpage and registration.
- Top copper carries the serial pairs. Layers 3 and 22 carry the north-south and east-west control segments respectively. Layer 24 supports the rear point-of-load contacts. Ten inner ground layers, four 12 V layers, two core layers, two memory layers, one I/O layer and one service layer share the rest. The raw and protected feed occupy separate regions of two layers. [The generator](layout.py) defines all 22 zones.
- The 4,420 through vias use a 0.48 mm land and 0.25 mm aperture. Vertical feed-throughs under the power blocks require qualified filled and capped via-in-pad construction. The effective aspect ratio, drill compensation and copper thickness require a fabricator review. The board rules are design screens. The 0.50 mm feed separation trial is not an insulation, creepage or transient rating.

## Boundary conditions

| Block | Assignment | Required change or evidence |
| --- | --- | --- |
| J1, U2, U5 | 24 feed and 24 return contacts. U2 reserves the main hot-swap and protection function. U5 takes raw power for management. | Select actual parts and verify independent protection, inrush, safe operating area, fusing, isolation and fault handling. U2 cannot isolate the upstream U5 branch. |
| U3, U4 | Two 48 V to 12 V conversion blocks | Current sharing, synchronization, input and output filtering, backfeed and cooling. The TI example in the power study exceeds the reserved dimensions. |
| U20 to U35 | Sixteen multi-output blocks under U1. Each uses 52 core, 24 HBM, 9 I/O and 84 return sites plus 8 feed and 8 additional return sites and four control contacts. | Common outputs require coordinated multiphase control and sensing. Validate current limits, impedance and protection against asymmetric faults. A hypothetical 1 A terminal ceiling fails the stretch case. |
| U1 | 2,884 package contacts. The 2,704 power-field sites align to the rear blocks. | A real BGA, escape, separate HBM rails, test functions, local bypass, bias, reset and boot requirements can change this interface. The terminal map includes no validated silicon. |
| J2, J3, J4 | Host x16, reference clock and two four-lane peer reservations | Select parts, AC coupling values, clock and protocol topology. Extract and measure differential loss, skew, reflections, crosstalk and bit errors. No Gen6 compliance claim. |
| U6, U7, J5 | Management, boot and debug abstractions | Resolve supervisor firmware, sequencing, electrical levels, bus loading and programming access. The R1 pull-ups reserve positions only. |
| C1 to C48 and remaining capacitors | Series positions and rail bypass | No validated dielectric, DC bias, voltage rating or value. Edge capacitors cannot establish local die decoupling. Verify the package, POL and board together. |

## Physical route checks

The [saved readback](routing.json) compares all 921 copper segments and every via with the generated source. It checks filled zone counts and net names. The serial check reconstructs the path of each polarity between terminal centres, follows the two halves of each TX coupling site and rejects branches, signal vias and unintended islands. It projects 45,324 points spaced at most 0.1 mm apart onto the actual layer 2 ground polygon, including a check against drill apertures. Samples include segment endpoints, so adjacent segments can repeat the same point. No sampled point missed the reference. This is a geometric test. It does not evaluate fringing fields, plane current paths, impedance, conductor roughness or signal loss.

The [host-distance comparison](routing.json) uses the centre of each proposed host block and the 64 U1 data contacts. Switching from Q0 to Q2 reduces the mean straight-line distance from 68.714 mm to 41.765 mm. Q3 has the same mean. Q2 is closer to the transmit half. The R1 assignment is in [interfaces.csv](../die/interfaces.csv). Only one endpoint is active. The original memory study retains Q0 for traceability. The carrier tracks from the U1 field to J2 are separate. No internal package route has been validated.

## Reproduction

Run from the M12 root. The full audit uses KiCad CLI 10.0.8 on a disposable copy. It re-exports XML and refills the board zones before running all track checks and schematic parity.

~~~sh
python -B board/parity.py --xml board/netlist.xml --board board/kicad/M12.kicad_pcb
python -B board/routing.py --check
python -B audit.py --cad
~~~

The distributed [XML export](netlist.xml) stores the schematic source as a project-relative filename. It omits the private checkout directory. [The ERC report](erc.json) includes all severities and ignores only the SPICE model category. [The PCB report](drc.json) ignores no categories. The project enables additional categories for courtyards, pad types, via alignment and four-way junctions. No violations were waived.

To regenerate into a new directory outside the package, use the commands below. The unfilled source and the filled native board have different serializations. Compare logical and copper records. Do not rely on byte equality after a KiCad save.

~~~sh
python -B board/generate.py ../m12-scratch
cd ../m12-scratch
kicad-cli sch erc --severity-all --format json --output ../erc.json --exit-code-violations M12.kicad_sch
kicad-cli pcb drc --refill-zones --save-board --all-track-errors --schematic-parity --format json --severity-all --output ../drc.json --exit-code-violations M12.kicad_pcb
~~~

The project excludes production manufacturing files. A qualified revision requires real part data, a fabricator design review, electrical simulations and safety engineering. See [power and PCIe](../engineering/README.md) for the numerical failure cases.
