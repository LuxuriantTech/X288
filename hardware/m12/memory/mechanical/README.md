# X288 mechanical reservations

[Inspect the assembly offline](../Explore-X288.html) · [M12 STEP](X288-M12-Concept.step) · [M20 STEP](X288-M20-Concept.step)

These are named solid volumes for an engineering review. They include keep-outs and schematic board zones along with nominal parts. They cannot be manufactured as a complete assembly. They contain no routed copper, BGA pattern, detailed HBM package, actual cooling channel or component pinout. A 64 GB stack must be requalified mechanically. Its height cannot be inferred from these drawings.

The XY origin is the centre of the PCB. The top view uses +Y north and +X east. Bottom Z is the underside of the PCB. All CSV dimensions are millimetres. Each row contains an XY centre, bottom height, width, depth and height. The [M12](M12-zones.csv) and [M20](M20-zones.csv) tables share a 180 × 240 mm carrier reservation. H00 and Q0 identify the first memory and compute site. Prefix T marks an interface allowance. Prefix K marks a keep-out rather than installed hardware.

The [geometry checks](geometry.json) test 1,431 and 2,415 distinct pairs of volumes, board bounds, interposer margin, memory ownership and plate clearance. Face contact is allowed. [STEP verification](step-check.json) reopens all roots with Open CASCADE, checks shape validity and compares the 124 solid bounding boxes to the source. It does not check the vendor dimensions, electrical reach or assembly tolerances.

Run the following from the project root on a copy. The first two need Python only. The third needs cadquery-ocp-novtk 7.9.3.1.1. The STEP files contain separate named root solids.

~~~sh
python -B mechanical/geometry.py
python -B mechanical/view.py
python -B mechanical/step.py
~~~

To independently reproduce [the projection](P06-projection.json), obtain the P06 board from [the pinned v2.5.0 tag](https://github.com/LuxuriantTech/X288/blob/v2.5.0/hardware/p06/X288.kicad_pcb). The parser targets that exact KiCad serialization. The checksum covers the original bytes. Replace BOARD_PATH with the local file path.

~~~sh
python -B mechanical/check_p06.py BOARD_PATH --check
~~~

The projection counts front-side origins strictly inside a hypothetical substrate centred at U1. It is an early screen. Counting no origins does not imply a compatible board.
