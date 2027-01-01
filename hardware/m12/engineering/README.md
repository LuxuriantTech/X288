# X288 M12 | Power, cooling and host interface review

**Decision for the 180 × 240 mm carrier. Keep vertical point-of-load conversion as a layout experiment. Hold fabrication, connection and power-up.** The 576 GB target fits the capacity arithmetic. Its fastest traffic scenario leaves only 14.45 W of nominal input margin. A modest loss change exceeds the rack allocation. The physical limits most likely to force another layout are the common-rail current distribution, backside cooling and PCIe package escape.

[Results](screen.json) · [Calculation source](screen.py) · [Regression tests](test_screen.py) · [Board files](../board/) · [Package study](../die/)

Run these commands from this directory with Python 3.10 or later. No third-party modules or CAD installation are needed.

~~~sh
python -B screen.py --check
python -B -m unittest -v test_screen
~~~

Running the script without the flag regenerates the JSON. Inputs are explicit in the source. It evaluates a proposed electrical allocation independently of the CAD, without extracting copper or checking connectivity. Reconcile the assumptions below with any revision of the contact map. The model contains six named cases, a 72-point sweep and separate sensitivities for the physical paths. Nine tests exercise accounting, limits, units, geometry and failure cases. Two more read the sibling [board generator](../board/layout.py) to compare the allocation against the proposed power contacts, face-to-face vias and PCIe pair geometry. These checks cover arithmetic and the generator contract only.

## 1. Power at the rack boundary

For 72 identical modules and a fixed 30 kW allowance for the rest of a 120 kW rack, each board gets **1,250 W at its DC entry**. This assumes the reserve covers all upstream losses, switches, CPUs, fans and cooling charged to the rack. Confirm the facility measurement boundary, redundancy rules and transient caps before relying on it. No slot power is credited.

The memory scenario uses twelve 48 GB stacks, 2,048 data lines per stack. [Samsung describes 48 GB samples](https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples). The [Cadence HBM4E PHY example](https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html) specifies 12.8 Gb/s per pin and 32 channels. The 14 Gb/s stretch target needs different or requalified IP. Neither source supplies a matched X288 stack, controller, interface, power map or purchase commitment. All HBM data routes stay inside the package.

| Scenario | Core W | Gb/s per pin | Data activity | pJ/bit | Entry W | Margin W |
|---|---:|---:|---:|---:|---:|---:|
| Reduced load | 400 | 12.8 | 50% | 1 | 783.47 | +466.53 |
| Study point | 600 | 12.8 | 75% | 1 | 1,109.16 | +140.84 |
| Stretch | 600 | 14 | 100% | 1 | 1,235.55 | +14.45 |
| Lower efficiencies | 600 | 14 | 100% | 1 | 1,347.75 | −97.75 |
| Higher transfer energy | 600 | 14 | 100% | 2 | 1,637.71 | −387.71 |
| Higher core load | 750 | 12.8 | 75% | 1 | 1,284.49 | −34.49 |

**Calculation.** Multiply 24,576 data lines by pin speed and activity. At 12.8 Gb/s, the raw ceiling is 39.3216 decimal TB/s. The study point moves 29.4912 TB/s at the pins and charges 235.9296 W for data transfers. At 14 Gb/s and full activity, these rise to 43.008 TB/s and 344.064 W. The inclusive pJ/bit term covers incremental stack and logic-side PHY activity once. Useful application throughput will also depend on commands, refresh, contention, locality and the die links. A crossed mesh or reread can change traffic and energy independently of model size.

Add 48 W for memory background, 55 W for package I/O and fabric, and 10 W for service to the core and transfer terms. Divide by 0.97 × 0.90 × 0.98 for intermediate conversion, load conversion and a lumped distribution allowance. The loss corner uses 0.95 × 0.86 × 0.96. Service is a separate branch with the same assumed aggregate efficiency. It draws no current from the 12 V pair of converters. These are hypothetical flat efficiencies and loads. Replace them with rail-specific loss curves and measured workload traces. Use separate traces for inference prefill, decode, backward passes, optimizer updates and collective bursts, including the worst simultaneous demands.

Only **356.425 W** remains for dynamic transfers at 600 W core under the nominal assumptions. Full 14 Gb/s service therefore requires at most **1.036 pJ/bit** even before a separate margin for transients. The stretch rack estimate is 118.96 kW. The doubled-energy case reaches 147.92 kW. In the fixed-efficiency sweep 25 of 72 points exceed 1,250 W. The grid has no probability weights. None of these operating points is a measured TDP or a safe operating limit.

## 2. Interrogate the current paths

**Entry.** The [Open Rack V3 power shelf output interface](https://www.opencompute.org/documents/ocp-open-rack-v3-power-output-connector-rev2-0-pdf/#page=5) gives a 46–52 V reference range for its own connector. Its current ratings do not transfer to a board connector. Treat 40 V only as an extra low-voltage stress case. A regulated constant-power load draws more current as voltage falls, until protection intervenes.

| Input at 1,250 W | Total A | Peak A per contact with 24 per polarity and 1.25× imbalance | Count per polarity at assumed 1.5 A | At assumed 2 A |
|---|---:|---:|---:|---:|
| 52 V | 24.04 | 1.25 | 21 | 16 |
| 48 V | 26.04 | 1.36 | 22 | 17 |
| 46 V | 27.17 | 1.42 | 23 | 17 |
| 40 V stress | 31.25 | 1.63 | 27 | 20 |

For each polarity use the ceiling of 1.25 × current divided by the assumed per-contact allowance. A 24+24 allocation fails the 40 V case at 1.5 A. Require a supplier curve with all contacts loaded at temperature, contact resistance after aging, mating limits, fault current and connector retention. [TE describes simultaneous-contact derating](https://www.te.com/content/dam/te-com/documents/industrial/global/Intercontec_615915_CH_EN_K2_w.pdf#page=15). Do not assume live mating, isolation or a specific fault-clearing ability. Establish coordinated overcurrent, inrush, under/overvoltage, reverse-current, overtemperature, telemetry-loss and emergency-off behavior with the platform owner. Protection and all intermediate pads must carry the actual branch current.

**Intermediate bus.** The stretch point implies 98.93 A total at 12 V. Two equal converters would each deliver about 594 W and dissipate roughly 18.4 W. Confirm control stability, sharing, startup, backfeed and a failed converter with the supplier. [TI's 2 kW reference](https://www.ti.com/tool/TIDA-050095) reports 97.5% full-load efficiency at 48 V and measures 58.4 × 36.8 × 18 mm. It cannot fit either original 64 × 16 × 10 mm DC reservation. This illustrates why efficiency and physical fit need independent evidence. No converter has been selected.

For the 16 backside modules alone, the estimated 12 V current is 98.93 A. A uniform four-tap model starts 85 mm north of centre and feeds four rows at 22.5 mm pitch. Assume four 35 µm sheets each for supply and equivalent return, 80 °C copper and uniform width after deductions for holes and keep-outs. Integrate each segment with 100%, 75%, 50% and 25% of current respectively. These widths describe effective current paths, not measured CAD cross-sections.

| Effective width | Far-row loop drop | Bus loss | Distribution allowance remaining after bus and 20 µm output barrels |
|---|---:|---:|---:|
| 90 mm | 28.44 mV | 2.35 W | 10.36 W |
| 45 mm | 56.88 mV | 4.70 W | 8.01 W |
| 15 mm | 170.63 mV | 14.09 W | −1.38 W |

The 15 mm case already breaks the 98% assumption. At all widths the rest must cover entry and protection copper, contacts, transitions and other losses assigned to this boundary. The 21.37 W stretch distribution term **already includes** the estimated bus and barrel losses. Do not add them again. This lumped allocation places losses after load conversion for bookkeeping. Replace it with a node-by-node network once a physical design exists.

### Why the lateral alternative was rejected

At 600 W and 0.75 V, two equal banks each carry 400 A. The original regulator edge lies 18 mm from the package edge. Even this short path through continuous 65 mm wide, 35 µm copper at 80 °C drops 67.43 mV per sheet at 400 A. Four parallel feed sheets and six dedicated return sheets produce 28.10 mV loop drop, exceeding a hypothetical 22.5 mV DC allocation. Equal supply and return sections need 13.64 mm² **per leg per side**, or six sheets each way. At 40 mm they need 30.30 mm² or fourteen each way. This omits vias, solder, necks, shared ground and package losses.

The calculation uses R = ρL/A with ρ at 20 °C of 1.7241 × 10⁻⁸ Ω m and a linear coefficient of 0.00393/K, based on the [NBS copper tables](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31.pdf). Actual copper thickness, plating, temperature and conductivity need a fabricator guarantee. The [IPC-2152 scope](https://www.ipc.org/TOC/IPC-2152.pdf#page=5) addresses current and temperature rise. DC voltage drop alone cannot establish ampacity.

### Backside conversion candidate

The proposed 4 × 4 array has 16 abstract three-output blocks. Each delivers about 65.44 W to the package in the stretch case. It draws about 6.18 A at 12 V or 0.97 A on a stressed input contact with eight feeds, eight local returns and 1.25× sharing factor. Each block dissipates about 7.42 W in conversion alone. [Infineon describes vertical power modules](https://www.infineon.com/application/intel-cpu-voltage-regulator-ics), but no published device is assumed to implement this pinout or these three rails.

For a deliberately conservative HBM rail test all memory transfer energy is charged to 1.1 V. The physical split among core, PHY, I/O and multiple stack rails is unknown. A different split can increase core current. Require a vendor power tree before freezing these counts.

| Stretch rail | Total A | Reserved pins per block | Mean A per pin | 1.25× A per pin | Required pins per block if limited to 1 A |
|---|---:|---:|---:|---:|---:|
| Core 0.75 V | 800.00 | 52 | 0.962 | 1.202 | 63 |
| HBM 1.1 V | 356.42 | 24 | 0.928 | 1.160 | 28 |
| I/O 1.8 V | 30.56 | 9 | 0.212 | 0.265 | 3 |
| Common output return | 1,186.98 | 84 | 0.883 | 1.104 | 93 |

At the example 1 A limit the 13 × 13 field would need 187 sites per block, exceeding 169. With a hypothetical 40 A sustained per phase after thermal derating and the same sharing factor, each block would need at least two core, one memory and one I/O phase equivalents. These counts omit ripple and transient margin. The 3.3 V service allocation adds 3.03 A separately. Define the actual controllers, coordinated phase timing, remote-sense points, load line, recovery, sequencing, fail-off logic and output isolation. Sixteen ordinary independent feedback loops cannot be assumed stable on common rails. Require impedance versus frequency and spatial step-load analysis through the package, including capacitor bias, ESR, ESL and control response.

For one straight 3.2 mm plated barrel per output contact assume 0.25 mm finished diameter before fill and uniform radial wall t. The annular section is πt(0.25 + t) in mm². No fill conductivity is credited. Equal sharing gives an optimistic total I²R loss. The stressed core loop uses 1.25× both the mean core and common return currents locally.

| Barrel wall assumption | Resistance at 80 °C | Stressed core barrel loop | Total barrel heat, equal sharing |
|---|---:|---:|---:|
| 15 µm | 5.46 mΩ | 12.59 mV | 11.76 W |
| 20 µm | 4.02 mΩ | 9.27 mV | 8.66 W |
| 25 µm | 3.16 mΩ | 7.28 mV | 6.80 W |

This test isolates the vertical path. It excludes shared planes, current crowding, joints, spreading into the substrate, contact degradation and local hot spots. Map the real topology with an electrothermal solver and assess one open contact, a failed module, asymmetric die loads and coincident current steps. Do not count plane bypasses as available redundancy without that analysis.

## 3. Cooling has two separate load paths

The stretch case places **1,047.06 W on the package and 188.49 W elsewhere**. The second number comprises 118.71 W in the backside converters, 36.72 W in intermediate conversion, 21.37 W in distribution and 11.69 W for the entire service branch. A 108 × 108 mm top plate alone gives no evidence that the backside modules, entry contacts or converters can reject their heat. Reserve a second thermal path and demonstrate that its load frame, clearances and coolant routing coexist with the backplate and solder joints.

For a water-like approximation of 1 kg/L and 4,180 J/(kg K), bulk rise is heat divided by mass flow and specific heat. The package alone needs an ideal 3.006 L/min to limit bulk rise to 5 K, or about 216 L/min for 72 identical parallel loads before any other cooling duty. This is a heat balance, without pressure drop, pump efficiency, fluid compatibility or flow distribution. A real fluid mixture and manifold need their own curves.

For a hotspot sensitivity study, assign 25% of transfer heat to logic PHYs and 75% to stacks, keeping total package heat constant. Allocate other package I/O to logic. A stressed individual site at 1.25× its group mean sees 0.579 W/mm² on a 20 × 20 mm logic die or 0.221 W/mm² on a 12 × 12 mm stack. The 1.25× factor tests one local peak at a time. It does not increase total heat.

Using the 0.30 mm interface allowance as a hypothetical full bond line, the one-dimensional drop is heat flux times thickness divided by effective conductivity. Subtract the outlet temperature and this drop from an illustrative 85 °C ceiling. The remainder must accommodate silicon or stack gradients, contact resistance, plate spreading, fluid film, tolerances, aging and margin. Neither a real junction limit nor a real bond line is available.

| Inlet | Flow | Interface conductivity | Bulk rise | Logic interface drop | Remaining logic temperature budget |
|---|---:|---:|---:|---:|---:|
| 35 °C | 3 L/min | 6 W/(m K) | 5.01 K | 28.95 K | 16.04 K |
| 35 °C | 3 L/min | 3 W/(m K) | 5.01 K | 57.89 K | −12.90 K |
| 45 °C | 1.5 L/min | 6 W/(m K) | 10.02 K | 28.95 K | 1.03 K |

The weak-interface case exceeds the illustrative ceiling even with zero remaining resistance. The hot-inlet case leaves almost nothing for the plate itself. Obtain individual logic, base-die and DRAM limits and model the coupled heat map before selecting a cooler. Require thermal test vehicle data for flow versus pressure drop, temperature rise, worst-case flatness, clamping, leakage, corrosion, loss of flow and independent shutdown. The [OCP cold-plate test specification](https://www.opencompute.org/documents/ocp-cold-plate-test-specification-v1-0-0-pdf-1/#page=14) describes thermal resistance measurements across flow points. A plate-to-inlet measurement has a different boundary from this junction-to-outlet sensitivity.

## 4. PCIe Gen6 channel screen

The [PCI-SIG overview](https://pcisig.com/blog/why-did-pcie%C2%AE-60-specification-adopt-pam4-there-are-many-reasons) specifies 64 GT/s PAM4 at 16 GHz Nyquist. For x16, the raw limit is 128 GB/s per direction or 256 GB/s summed. FLIT, protocol and application overhead reduce useful transfer. The host cannot substitute for local HBM bandwidth.

The model proposes 16 transmit and 16 receive pairs at J2, plus a reference-clock pair, adjacent grounds and sidebands. Transmit paths have two coupling reservations per pair. Require the other end's transmitter coupling definition before accepting the receive path. Confirm reference clock mode, jitter, reset timing and sideband voltage domains. Peer links require separate protocols and separate channel analyses.

Use positive loss magnitudes at 16 GHz. [PCI-SIG's webinar, slides 15–17](https://pcisig.com/sites/default/files/files/PCI-SIG%20Cabling%20Webinar_FINAL.pdf#page=15) illustrates 32 dB pad-to-pad with 8 dB root complex, 15.5 dB system and 8.5 dB card. This custom module has no negotiated system split. Borrow 4.6 dB for the endpoint package from the [Synopsys and Tektronix CEM example](https://www.synopsys.com/dw/doc.php/wp/How_the_Doubling_of_Interconnect_Bandwidth_with_PCIe_6.0_Impacts_IP_Electrical_Validation_wp.pdf#page=3) and assign 1.25 dB to local pads, coupling and launch discontinuities. Count the mating interface once when agreeing reference planes with the host. The remainder for PCB trace is 2.65 dB.

| Nominal span | Assumed loss per inch | Package | Card total | Margin to 8.5 dB |
|---|---:|---:|---:|---:|
| 51.75 mm | 0.7 dB | 4.6 dB | 7.28 dB | +1.22 dB |
| 51.75 mm | 1.0 dB | 4.6 dB | 7.89 dB | +0.61 dB |
| 51.75 mm | 1.5 dB | 4.6 dB | 8.91 dB | −0.41 dB |
| 70 mm | 1.0 dB | 4.6 dB | 8.61 dB | −0.11 dB |
| 51.75 mm | 1.0 dB | 6.5 dB | 9.79 dB | −1.29 dB |

The 51.75 mm value is the centre-to-centre Y span used for sensitivity. The generator's nominal copper lengths are approximately 51.60 mm for TX excluding the 0.56 mm component gap and 51.92 mm for RX. Matched P/N drawing lengths cannot establish electrical skew. The first study put the port in Q0 in the northwest. R1 enables Q2 in the southwest to reduce the distance to the south-facing contact row. See the [64 data contact projections](../board/routing.json). The [die interface study](../die/interfaces.csv) uses the board connector as its HOST target. Do not add its entire distance again to the carrier span. Extract the package up to the actual ball reference plane. If its loss consumes the margin, revisit the PHY location, connector position or link target.

Require frequency-dependent package, launch, coupling, connector and host S-parameters plus transmitter/receiver models, crosstalk aggressors, jitter, skew, return loss, mode conversion, equalization and error-rate analysis at process and temperature corners. Assign numerical impedance and tolerance requirements under the selected PHY and connector agreement. A 0.13 mm line with a 0.19 mm nominal pair gap on an outer layer over ground is a drawing choice. Confirm impedance with the finished dielectric, copper profile, mask and etch tolerance. Use test coupons and de-embedded measurements for correlation. No eye diagram, channel certification or retimer-free guarantee follows from this loss sum.

## 5. Conditions for a new physical revision

| Review item | Evidence needed before release |
|---|---|
| Input and service | The U5 service branch takes raw VIN48 ahead of U2 in the reviewed layout. Establish independent branch protection and fault isolation if always-on service is required. U2 shutdown alone cannot be credited with removing this load. Review interlocks and qualified component ratings against the actual platform. |
| Stack-up | Obtain a fabricator-approved 24-copper-layer build to 3.2 mm, including pressed thickness, glass style, dielectric properties versus frequency, copper balance, minimum finished foil, registration, warp, drill limits and material expansion. Review reference continuity through every escape and the two split power layers. |
| Vias and attachment | The 3.2/0.25 ratio is 12.8 using the assumed finished bore. Specify the actual production drill separately. A 0.48 mm land around a 0.25 mm aperture leaves 0.115 mm nominal radial difference before registration and production-drill allowances. Confirm minimum annular ring, fill voids, cap planarity, barrel wall at the centre, thermal cycling and cross-section coupons. [IPC's via protection discussion](https://www.ipc.org/system/files/technical_resource/E7%26S22_04.pdf#page=39) identifies filled and capped Type VII as a via-in-pad candidate. A via drawn in a pad does not specify that process. |
| Decoupling and controls | Capacitor arrays at the board sides cannot demonstrate local transient response under U1. Obtain effective capacitance versus bias, package and POL integration, loop inductance, rail-specific AC impedance, current sharing, telemetry fanout, signal levels, addresses, pull-up values and timing. |
| Mechanical integration | The original side VR zones and full-width peer reservations describe the earlier envelope. Reconcile them with the backside blocks and actual connectors. Resolve cooling on both faces, board bow, socket or BGA process, retention load, solder fatigue, inspection access and repair clearance. Obtain a coupled stress and flatness review for the 100 mm package. |
| Evidence boundary | The archived [P06 study](https://github.com/LuxuriantTech/X288/tree/v2.5.0/hardware/p06) used a 128 × 200 mm, 20-layer board and a 96 mm package. Its connector mismatch, regulator height and unresolved protection prevent reuse as an approved design. Neither its checks nor a clean M12 schematic and PCB comparison establishes component availability, current rating, signal integrity, thermal performance, yield or safety. |

**Next engineering decision.** Obtain a qualified package ball map, controller and power-module proposals, stack voltage tables, a host channel allocation and a two-sided cooling envelope. Recompute the worst rail and channel from those inputs. If the proposed modules or connector cannot fit, revise the geometry before routing around their placeholders. No fabrication data, live test procedure or authorization to energize is supplied.
