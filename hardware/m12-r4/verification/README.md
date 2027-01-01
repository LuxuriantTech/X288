# Integrated cluster verification

Run from the study root with Python 3.10 or later. The reference uses only the
standard library. Fresh RTL simulation requires Icarus Verilog and vvp on PATH.
The recorded run used Icarus 13.0.

```sh
python -B -S verification/audit.py
python -B -S verification/audit.py --rtl
```

The first command regenerates the vectors, checks the hashes of the test code
and five RTL sources, and verifies coverage and accounting in `results.json`.
It does not run RTL. The second runs both memory mappings and five negative
controls in a temporary directory, then compares every reported counter with
the archive. Only use `--rtl --record` to replace the archive after reviewing
an intentional change. Source hashes cover the raw file bytes, including LF
line endings.

## Arithmetic and stimuli

`reference.py` builds deterministic descriptors and memory images independently
of the workload model. Its xorshift32 generator starts at `0x58120417`. For
floating point, the oracle validates the original FP32 inputs, rounds each
operand to BF16 with ties to even, and represents finite operands as signed
integers in units of 2^-149. It adds the full product to the shifted accumulator
in units of 2^-298 and rounds once to FP32 after each term. It applies the R3
tiny-result check before rounding and returns positive zero for exact
cancellation. DOT2 sign-extends each byte separately and wraps the sum at
32 bits. Directed anchors check the oracle against fixed output words.

Each bank map runs the same data. The 352 successes include 320 mixed jobs,
16 directed arithmetic jobs and 16 address and length boundary jobs. Those
successes contain 3,551 BF16 terms in 235 descriptors and 2,911 DOT2 terms in
117 descriptors. Directed cases include both halfway parities, nearby values,
ordered cancellation, signed zeros, large exponent differences, seeded wrap,
negation, ReLU, gating, address 4095, stride 255 and length 255. Mixed groups
queue a second descriptor on each lane while prior results are pending.

## What the simulation observes

`stress.sv` loads and inspects memory through the host port outside computation.
It checks each accepted core store by core, destination, count and data, then
matches the reply before allowing a successful completion. The monitor also
checks stalls on core requests and lane completions, live lane ownership,
single-access banks, read payloads, parity flags, outstanding response counts,
timeouts and unexpected traffic after flush. It reads back every destination.
The two mappings each accepted 464 descriptors.

| Outcome per map | Descriptors | Effect on destination |
| --- | ---: | --- |
| Success | 352 | Exactly one acknowledged store |
| Invalid length, flags or final address | 16 | No store |
| Unsupported number or arithmetic fault | 16 | No store |
| Read parity error | 16 | No store |
| Injected error on write acknowledgement | 16 | Store already committed |
| Reset before first store | 16 | No store |
| Reset on first pending write reply | 16 | One committed store in the group |
| Reset with all completions stalled | 16 | All 16 stores committed |

The first five rows retired 416 descriptors. The final three flushed 48.
There were 385 core stores and 384 acknowledged stores per map. A synchronous
reset discarded the one remaining acknowledgement. The host readback confirms
that this write survived. The parity tests flip bank-zero parity bits in the
simulated array for seeds, operands and gates. A separate simulation force
sets the reply error during selected write responses. This tests error
propagation after commit because the physical storage model reports parity
errors only on reads.

In `results.json`, stall counts sum blocked lane or port cycles. Full cycles
have all 16 descriptors live, and four-bank cycles have four simultaneous
core transfers. Counters include traffic from flushed jobs. These are stress
coverage measurements, with deliberately imposed stalls and differing reset
points. They do not measure workload speed.

## Negative controls and limits

The runner edits one temporary RTL copy at a time for the default mapping.
It substitutes halfway rounding upward at BF16 conversion and at FP32
accumulation, adds a unit bias to DOT2, repeats a store, and suppresses a
memory error. Each mutation must compile, then fail with the expected
scoreboard diagnostic. A tool failure or timeout does not qualify.

These are finite, deterministic simulation checks. They assume the documented
synchronous SRAM latency, distinct destinations, initialized reads and caller
ordering of dependencies. They do not establish exhaustive equivalence,
physical fault rates, asynchronous behavior or timing closure.
