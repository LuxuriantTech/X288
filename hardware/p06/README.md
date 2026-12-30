# X288 P06 engineering reference

**Do not manufacture, connect or energize this board.** This is a preliminary design with internal interface models, unresolved component choices and unqualified power, thermal and signal paths. No working X288 device has been fabricated.

The project contains the English KiCad schematic hierarchy, original P06 routing with English labels, project rules and project-relative symbol and footprint libraries. Use the project file X288.kicad_pro with KiCad 10.0.8. The schematic root is X288.kicad_sch. The PDF contains six explanatory pages followed by all 25 electrical sheets.

Verification on the English copy compared all 461 component references, 5,938 contact-to-net mappings and 199 nets to the original P06 design data. KiCad reported zero ERC violations. PCB DRC with schematic parity reported zero violations, unconnected items and parity mismatches under the existing rules. These checks cover consistency within the supplied model. The conceptual U1, power, connector and memory functions still need supplier-approved specifications and re-layout. A regulator is too tall for the current allocation, the candidate J1 connector has a different contact count, and protection F1 remains open.

The proposed module is independent of the CUDA performance measurements. No firmware, foundry kit, silicon validation, manufacturing authorization, production CAM outputs or public distribution license are supplied. The embedded IBM Plex PDF font subsets are subject to IBM-Plex-OFL.txt.

## Check coverage

See active-checks.json for the actual KiCad version, severities, disabled rule categories and counts. A zero violation count applies only to enabled checks. For example, the DRC configuration ignores missing courtyards and the ERC configuration ignores simulation model issues. The package symbols are design reservations. The main board was rechecked after ZIP extraction with project-relative libraries. No CAD rule setting was relaxed during translation.

To reproduce the enabled checks in a disposable copy using KiCad CLI 10.0.8, run the following commands from this directory.

~~~sh
kicad-cli sch erc --severity-all --format json --output ../erc.json --exit-code-violations X288.kicad_sch
kicad-cli pcb drc --format json --all-track-errors --severity-all --units mm --output ../drc.json --exit-code-violations --schematic-parity X288.kicad_pcb
~~~
