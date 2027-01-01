# Four engines with embedded RAM

The [lab wrapper](x288_lab.sv) drives a single clock and uses a small on-chip memory in place of DRAM. It is an experiment on a subset of X288. It contains neither an HBM interface nor a PCIe host. No physical FPGA board, pin plan, bitstream, power measurement or board timing constraints are included. Do not program hardware with this study.

## Controlled comparison

The three builds use the twelve-stack address map, the same engines and the same RAM. The device is an ECP5-85K in CABGA381, speed grade 8. nextpnr used seed 288 and a 50 MHz internal clock objective. The clock rates are estimates from the final routed paths. IO locations were assigned automatically. The 147 IOs have no external timing model. A different seed, timing model or board pinout can change the result.

| Address path | Internal clock estimate | 50 MHz goal | Critical path | Logic cells | Registers | 18 × 18 multipliers | RAM blocks |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| [Direct division](direct-route.json) | 13.38 MHz | Missed | 74.734 ns | 9,686 | 2,350 | 17 | 8 |
| [Constant reciprocal](reciprocal-route.json) | 35.08 MHz | Missed | 28.507 ns | 9,256 | 2,350 | 25 | 8 |
| [Shared and staged](staged-route.json) | 60.10 MHz | Passed internally | 16.638 ns | 8,696 | 2,564 | 22 | 8 |

The first two routes finished with a timing error. Their critical paths end at the RAM write enable. The last route ends the longest internal path at a stack ID register. All three raw nextpnr JSON reports are included. [The compact record](results.json) lists the exact clock target, source digests, host tests and learning traces. The resource columns use TRELLIS_COMB, TRELLIS_FF, MULT18X18D and DP16KD respectively.

### Why change the mapper?

A 41-bit physical address selects a quadrant, a stack and a local byte offset. The [original mapper](../rtl/x288_hbm_map.sv) divides a 31-bit unsigned line index by the number of stacks per quadrant. The [alternative](x288_hbm_map_fast.sv) multiplies by a rounded-up reciprocal, then shifts. For three and five stacks, the excess over the exact quotient is strictly below one third and one fifth respectively. The input bound guarantees that truncation yields the exact quotient. Only the lowest three remainder bits are necessary. Two stacks use a shift.

The [staged link](x288_staged.sv) moves mapping after the round-robin arbiter. The engines still validate address ranges. Synthesis prunes their unused stack and offset outputs. A register captures the granted address and a second register holds the decoded request until acceptance. The interface depends on the cluster's single outstanding request and the RAM's registered response. Reset is shared by the link and its peer.

### Cost of the extra registers

- The host waits **158 cycles** on the first two builds and **306 cycles** on the staged build for the same test. These are aggregate stall counts, not time per operation.
- A separate, full-address, sparse memory learning replay takes 4,055 cycles with the direct link and 6,256 cycles with the staged link. It checks every predicted output and weight update against a CPU implementation. The 16 recovered integer weights and loss traces match. This test runs in Icarus, outside the embedded RAM wrapper.
- A new design should overlap independent requests by tracking transaction IDs. First verify response ownership, ordering, error propagation, cancellation and reset. The current trace cannot establish a model throughput gain. The FPGA results cannot be scaled to an N2 clock or HBM bandwidth.

## Host protocol

The interface is synchronous. Present the request at a rising edge with host_valid and host_ready high. A registered reply is available during the following cycle. There is no reply backpressure. Addresses count 64-bit words. Write required input words before reading them. Initial RAM contents are unspecified. During a command the host must hold its request stable until the cluster becomes idle.

| Word index | Operation |
| --- | --- |
| 0x000 to 0x00F | Four write-only words per engine. Write byte addresses A, B and destination in the low 41 bits, then a descriptor. Bits 1..0 select DOT or UPDATE. Bits 17..2 give the beat count. Bits 33..18 give the signed INT16 scale. Keep upper bits zero. |
| 0x020 | Write a nonzero four-bit mask to start the selected engines together. Other bits must be zero. |
| 0x021 | Read the prior launch status. Each engine has two bits. Zero means success, one an invalid descriptor and two a memory fault. A new launch clears all status bits. |
| 0x800 + 64 × stack + word | Read or write one 64-bit word. Stack IDs start at zero. Each stack has 64 words. |

The backing array has 2,048 words. Each implemented stack exposes only its first 512 bytes, so 6 KiB is reachable with twelve stacks and 10 KiB with twenty. The upper windows fault without wrapping. An invalid host access returns reply_error. Reset clears the descriptors and cancels outstanding work while preserving committed memory writes.

## Replay

Run from the extracted project root with Python 3.11 or later and Icarus 13. The first command checks source digests, final path delays, resource counts and the six host traces. It also reruns the five single-engine configurations with the reciprocal mapper and repeats the staged learning simulation. The [testbench](tb_lab.sv) checks the first and last words of each window, concurrent launches, dot products, in-place updates, readback, bad addresses, reset and host stalls.

~~~sh
python -B fpga/verify_lab.py
python -B fpga/verify_lab.py --route
~~~

The second command additionally invokes Yosys and nextpnr-ecp5. It selects a native executable first, then a YoWASP executable. The archived runs used yowasp-yosys 0.72.0.0.post1310 and yowasp-nextpnr-ecp5 0.11.1.0.post826. The only expected route failures are the direct and reciprocal clock misses. The verifier checks the final machine-readable timing results including those failures. Differences from the saved evidence stop the replay.

Sources are staged in a temporary directory. The staged build replaces the cluster instance type in the wrapper with x288_staged. The same change is applied to the separate learning testbench and its contention counter reads the nested cluster. Each design keeps one mapper definition. The build uses synth_ecp5, check -assert, and the nextpnr device and seed recorded above. No programmer runs.
