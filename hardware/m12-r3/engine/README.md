# M12 R3 | Registered INT8 memory interface

[Design](m12_chiplet.v) · [Bench](tb_chiplet.sv) · [Integer reference](oracle.py) · [Evidence](results.json)

The `m12_chiplet` test vehicle runs 64 independent signed INT8 dot products through three memory ports. The revised RTL retains the R2 pinout. The internal `m12_int8_engine` is a scalar multiply-accumulate engine. The chiplet contains no SIMT instruction processor, HBM controller or PHY.

## What changed

R2 selected a requester, formed a row address, multiplexed the result and reduced parity in one path. R3 partitions engine `3*i+b` into stripe `b`, slot `i`. Each arbiter handles 22, 21 or 21 engines. Only three stripe interfaces rotate between physical ports. Returned data is registered once per stripe before reaching its engines. The multiplier also has a register before accumulation, with a final cycle to add the fourth product.

For an aligned byte base, let `(row, first) = divmod(base / 256, 3)`. Five radix-64 steps consume the 30-bit line number. Each dividend is in 0 through 191, where `floor(171*d / 512) = floor(d / 3)`. The sixth setup cycle launches the engines. Stripe `b` uses bank `(first + b) % 3` and row `row + i + floor((first + b) / 3)`. The bench independently inverts each observed bank address and checks record and word order.

1. A round-robin arbiter reserves one requesting engine. Its core enters a wait state and keeps the address index and result stable. A reservation is internal.
2. A buffer captures owner, operation, address and the low 32 data bits. Reads clear the data. A blocked buffer stops the preceding stage once its own reservation slot fills.
3. An output register holds the offer and both parity reductions. Thirty-two added sign bits cancel in the request XOR. All fields remain stable until a rising edge with valid and ready. Only that edge creates an external transaction.
4. The port allows one outstanding transaction. Acceptance of a response can load the next offer at the same edge. Nonblocking assignments deliver the previous owner, integrity result and data together on the next cycle. An engine fails on a response error or parity mismatch. The other engines continue.

These changes target the R2 setup path ending at request parity and reduce the selection network. RTL simulation cannot establish timing closure, hold margins, placement density or a reduction in route markers.

## Interface contract

All transfers use rising edges. Port zero occupies the low slice of each packed bus. Hold valid and payload until acceptance. Output payloads outside valid intervals are unspecified.

| Interface | Behavior |
| --- | --- |
| `cmd_*` | A 38-bit byte base starts a 16,384-byte frame aligned to 256 bytes. Valid bases end at 143,999,983,616. The 5-bit beat count is 1 through 31. Invalid descriptors complete with status 1 and no memory requests. |
| `req_*` | Each of three ports has a 36-bit local byte offset below 48,000,000,000 and 64-bit data. Request parity covers write, address and data. |
| `rsp_*` | Each accepted request needs one reply at least one cycle later. Response parity covers the original write flag and address, error and all returned data. Supply defined data even on faults and write acknowledgements. |
| `done_*`, `status`, `failed` | Success gives status 0. Status 2 marks failed engines in a 64-bit map. Completion remains stable until consumed. A damaged write acknowledgement can indicate failure after a store has committed. |
| `reset`, `drain`, `drained` | Synchronous reset discards the command, buffered offers, pending replies and completion. Peers must cancel their obligations on reset. Drain blocks new work until released. Drained requires both idle engines and a consumed completion. |

Engine `i` reads consecutive 8-byte beats starting at `base + 256*i`. Each beat contains little-endian pairs `x0 y0 x1 y1 x2 y2 x3 y3` of signed bytes. Products accumulate in signed 32 bits. A successful store sign-extends the result to 64 bits at offset 248. At most 124 products of magnitude 16,384 fit comfortably in the accumulator.

## Reproduce

Run inside this directory with Python 3.10 or later. Only the live command requires external executables, `iverilog` and `vvp` on PATH. The recorded simulator was Icarus 13.0.

~~~sh
python -B -S audit.py
python -B -S test_engine.py
python -B -S audit.py --rtl
~~~

The offline audit regenerates vectors, re-decodes packed signed operands, checks the original R2 vector digest and validates case coverage, counters, source hashes and negative controls. Six Python tests exercise the evidence checker. The live command compiles the design and bench in a temporary directory, compares all 20 PASS lines and runs ten separately corrupted designs. Each must compile and produce its designated fatal diagnostic. Add `--output fresh.json` to the live command to produce a separate report at a new path without depending on the archive. Source hashes normalize newlines to LF.

For a zero-delay gate replay, place the mapped top and matching functional cell models in a scratch directory. From here generate the bench inputs, then run Icarus in that directory. Replace the sample paths.

~~~sh
python -B -S -c "from pathlib import Path; import oracle; Path('/scratch/run/cases.txt').write_bytes(oracle.generate()[0])"
cd /scratch/run
iverilog -g2012 -s tb_chiplet -o sim.vvp cells.v mapped.v /path/to/engine/tb_chiplet.sv
vvp sim.vvp
~~~

Compare the 20 lines beginning with `PASS ` against `pass_log` in the archived evidence. The bench uses only the public pins. Functional replay excludes cell delays and extracted parasitics.

## Observations

| Workload | Reads | Writes issued | Service cycles |
| --- | ---: | ---: | ---: |
| 32 pairs per engine, ideal peers | 512 | 64 | 407 |
| Same operands, stalled peers | 512 | 64 | 814 |
| Base rotation by one | 64 | 64 | 217 |
| Base rotation by two | 832 | 64 | 1,192 |
| Last full frame, 124 pairs per engine | 1,984 | 64 | 2,672 |
| Mixed read, write and parity failures | 437 | 62 | 664 |
| All engines fail their first read | 64 | 0 | 55 |
| Three corrupted write acknowledgements | 128 | 64 | 377 |

The ideal workload costs 10 additional cycles over R2's 397. Its busiest port serves 22 engines with nine transfers each, at two cycles per transfer. Setup, offer preparation, registered response delivery and completion contribute 11 more cycles in total. Service starts after command acceptance and stops when completion becomes visible. The bench excludes deliberate completion backpressure and the following descriptor check. Stalls and waits sum per port and can overlap. Although the first 12 input records match R2 byte for byte, the changed pipeline samples a different sequence of simulated peer delays.

The eight added cases cover reset during division, buffering, reply refill and a held completion, simultaneous read errors, a 73-cycle write stall on each port plus a 41-cycle delay on engine 63, eager completion and recovery after reset. Three damaged write acknowledgements leave committed data intact. The original cases include a reset with both stalled and accepted traffic, five invalid descriptors and mixed faults. Ten negative controls corrupt arithmetic, request parity, read data, offer stability, response integrity, timing of reply ownership, completion, reset gating, row wrap and response routing.

This finite simulation checks selected workloads and hazards. It establishes neither exhaustive protocol correctness nor workload-level inference or training speed.
