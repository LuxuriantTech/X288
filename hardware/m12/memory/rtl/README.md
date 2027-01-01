# X288 vector RTL

This is a synthesizable command-driven accelerator with four signed INT16
lanes, one shared multiplier per lane and a 64-bit external memory port.
It executes one command and one outstanding memory transfer at a time.
The small implementation exercises the address and data paths. It has no
HBM PHY, training sequencer, DRAM timing model, cache, DMA or GPU dependency.

## Reproduce

From this directory use Python 3, Icarus Verilog and vvp on PATH. The second
command additionally needs Yosys or YoWASP Yosys.

    python verify.py
    python verify.py --synth --output rerun.json

The default seed is 288041. Add --work with a dedicated scratch directory
to retain simulation and synthesis logs. The runner overwrites scratch
files. results.json records source and vector digests, exact counts and tool
versions for the saved run. Generic counts sum internal gate and register
cells after synth -flatten -noabc and check -assert, excluding scope markers.
They do not measure silicon area, routed timing, power or memory bandwidth.

## Interface

Transfer a descriptor on a rising edge with cmd_valid and cmd_ready high.
A, B and dst are eight-byte aligned byte addresses. The unsigned 16-bit
beat count must be nonzero. Each beat packs four signed 16-bit integers,
least significant lane first.

| cmd_op | Reads | Writes |
| --- | --- | --- |
| 0 | All A and B beats | One signed 64-bit dot product at dst |
| 1 | A then B for each beat | Four signed lanes of saturate16(A - cmd_scale * B) per beat |

The signed scale is an integer. The update permits exact in-place writes
and rejects shifted source/destination overlap. The dot product writes
after all reads. All three ranges are checked before the first transfer.
On done_valid, status 0 means success, 1 means invalid descriptor or address
and 2 means transaction fault. Completion waits for done_ready.

Accept req_addr, req_stack, req_local, req_write and req_wdata together
when req_valid and req_ready are high. Reply once to **every** accepted read
or write with rsp_valid, rsp_error and read data. Hold the reply until
rsp_ready. The core accepts a response from the following cycle onward.
An error stops the operation. Earlier writes are not rolled back. Assert
synchronous active-high reset for at least one rising edge and flush the
external responder together with the core. There are no transaction tags.

## Address mapping and tests

The 41-bit byte mapper uses four quadrants, S stacks per quadrant and C
binary GiB per stack. It rejects addresses at or above 4*S*C*2^30. Bits
22 and 21 select the quadrant. Remove these bits from the 256-byte line
number, divide by S, and use the remainder for the stack slot. The quotient
and eight byte-select bits form the 36-bit offset. Only legal outputs are
meaningful. Synthesis parameters S/C tested are 2/36, 3/36, 3/48, 5/48
and 5/64. Division and remainder are by elaboration-time constants.

A Python oracle calculates signed results, expected transactions and
address mappings. The SystemVerilog testbench supplies a tagged behavioral
RAM with 65,536 word slots and checks actual requests, held payloads,
readbacks, response delays and completion stalls. The RAM backs selected
addresses only. High addresses, the last byte of every stack, boundary
crossings and rejected ranges are included. A dependent sequence computes
a dot product of 34, applies an in-place update with scale 2, then reads
the new weights to obtain 14. Separate tests cover extreme products,
saturation, bus faults and reset during a stalled read, pending response
and pending completion. These are seeded tests, not exhaustive proofs.
