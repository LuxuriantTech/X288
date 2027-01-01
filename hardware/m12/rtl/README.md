# X288 M12 | Four request ports and twelve memory banks

The synthesizable design connects four initiators to twelve independent bank interfaces. A second top level attaches four INT8 dot-product engines. Each engine reads both operands through the fabric and stores its result through the same interface. The memory behind each bank is external to the design. Simulation provides a bounded RAM model.

## Reproduce the checks

Use Python 3.10 or later, Icarus Verilog with SystemVerilog support, and Yosys or YoWASP Yosys for synthesis. The Python oracle uses the standard library. Run these commands from this directory.

```sh
python -B verify.py
python -B verify.py --synth --output rerun.json
```

The first command runs both benches. The second includes synthesis and writes a new report. Add `--work scratch` to retain generated traces and logs in a dedicated directory. [results.json](results.json) records the source and input digests, tool versions, counters, all CPU output values and generic primitive counts. Tool versions and line-ending transformations can affect comparisons of file digests.

## A bounded, reversible address map

The aperture contains **576,000,000,000 bytes** or **536.441802978515625 GiB**. Each bank gets exactly 48,000,000,000 bytes. A 576 GiB decoder would expose 618,475,290,624 bytes. The design accepts no such extension. Firmware reservations, ECC overhead and failed channels would require a separate usable-capacity policy.

[m12_map.sv](m12_map.sv) accepts 41-bit physical byte addresses. Only addresses below the exclusive decimal limit are legal. Decode outputs are unspecified for illegal addresses. Each of the first 68,664 groups holds four 2 MiB quadrant stripes. The last group begins at byte 575,995,379,712. Its four stripes each contain 1,155,072 bytes. This special case avoids overflowing the first quadrants or leaving inaccessible space on the last ones. Software that only maps full 2 MiB pages needs a separate policy for this tail.

For group index `g`, quadrant `q` and byte position `x` inside the quadrant stripe, the forward mapping is

```text
stream        = g * 2097152 + x
line, byte    = divmod(stream, 256)
row, slot     = divmod(line, 3)
bank          = 3 * q + slot
local_byte    = 256 * row + byte
```

The per-quadrant stream continues across group boundaries. Given a bank and local byte, recover `q, slot = divmod(bank, 3)` and `row, byte = divmod(local_byte, 256)`. Reconstruct the stream as `256 * (3 * row + slot) + byte` and divide by 2 MiB to recover `g, x`. The physical byte address is `g * 8388608 + q * stripe_size(g) + x`. Every quadrant contains 144,000,000,000 bytes, a multiple of 768. These inverse operations put every legal bank byte at one unique physical address.

The RTL implements unsigned division by three with a constant reciprocal. The Python oracle uses integer division and checks the inverse. The bench compared 44,555 addresses, including both endpoints of all 18,048 final-group 256-byte stripes, all twelve final bank bytes, group transitions, random bytes and rejected addresses. Sampling does not exhaust the full aperture.

## Interface contract

[m12_fabric.sv](m12_fabric.sv) exposes four request and response channels and twelve independent bank request and return channels. Lane 0 occupies the least significant bits of every packed bus. Each transfer moves one aligned 64-bit word. Bank offsets are 36-bit byte addresses. Both reads and writes require a reply.

* Transfer on a rising edge with valid and ready asserted. A producer must assert valid independently of ready and hold its payload until acceptance. Each bank must wait until at least the following cycle to return a request. Bank data and error must remain stable while blocked.
* Each bank arbitrates in round-robin order. The selected requester stays locked while the bank stalls. On acceptance the bank records its owner and the port records its response source. A stalled return stops that bank and its owner. Unrelated pairs remain free to move. Each bank and each port has one outstanding slot. A slot reopens on the cycle after response acceptance.
* An unaligned or out-of-range word produces a local error response without issuing a bank request. Bank errors propagate to the owner. Reset suppresses transfers and clears pending, locked and local error state on the active clock edge. Both peers must cancel outstanding transactions on reset. Already committed stores persist.
* [m12_gemv.sv](m12_gemv.sv) accepts one descriptor per engine with two source byte addresses, one destination byte address and 1 to 65,535 eight-byte beats. Each beat contains eight signed INT8 lanes. The signed 35-bit sum covers the entire descriptor range and is sign-extended to 64 bits for storage. Completion status 0 means success, 1 means invalid descriptor and 2 means a bank error. Software must order conflicting descriptors and avoid overlapping output writes.

## Evidence

[oracle.py](oracle.py) generates reproducible CPU expectations. [tb_fabric.sv](tb_fabric.sv) compares request offers, grants, offsets, write data, response routing, payloads and errors cycle by cycle. Across 6,150 cycles, 2,790 requests were accepted, 2,785 returned and reset cancelled five. The trace includes six complete arbitration rounds with all ports targeting the same bank, 22 cycles with four simultaneous grants, 210 local errors and 141 injected bank faults. Other ports issued 91 requests during a 60-cycle stall on port 0.

[tb_gemv.sv](tb_gemv.sv) runs a 32 by 512 signed INT8 matrix-vector product in eight batches of four rows. All 32 stored results matched the CPU integer sums in each layout. Each run issued 4,096 reads and 32 writes for 16,384 multiply-accumulates. Every address in the bench RAM is bounds-checked. A separate fault run checks invalid extents, misalignment, failed reads, failed writes, completion status and preservation of destination sentinels.

| Layout and transport | Simulated cycles | Peak accepted requests per cycle |
| --- | ---: | ---: |
| Four local vector copies, independent banks | 2,080 | 4 |
| One shared vector in quadrant 0, independent banks | 4,242 | 4 |
| Four local copies, one global outstanding transaction | 8,272 | 1 |

The serialized and parallel tests use identical descriptors and an ideal one-cycle bank response. The serialized run took 3.977 times as many cycles. The count includes command acceptance through completion acknowledgement for each batch. Preloading RAM and creating the extra 1,536 bytes of vector copies are outside the measured interval. The ratio applies only to this simulated workload.

Yosys 0.72 generic synthesis with flattening and ABC disabled reported 21,093 primitives for the fabric alone and 48,593 for the integrated top including the fabric. Both passed structural checks. Counts exclude scope markers and external storage. The runs establish no physical area, clock rate, power, delivered bandwidth or manufacturing readiness. There is no HBM PHY, DRAM timing controller, die-link implementation, cache coherence, ECC, virtual memory, physical layout or trained hardware in these tests.
