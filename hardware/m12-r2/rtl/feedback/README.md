# BF16 feedback and four independent accumulations

The [wrapper](m12_feedback.v) adds four FP32 sums, a stream tag and a readiness check to the [four-stage BF16 lane](../bf16/README.md). Each accepted operation consumes two BF16 inputs and the previous sum for that stream. Its result and per-operation flags retire in issue order. The sink must accept every valid result. There is no output backpressure.

The input producer holds each request until accepted. An operation accepted at rising edge t produces a registered result just after t + 3. The next update to that stream may enter at t + 4. A bypass forwards a returning sum to avoid reading the previous register value. Reset discards in-flight work and clears all sums. The numerical policy, including flagged exceptions that write zero, is inherited from the lane.

## Functional checks

Run `python -B -S trial.py --rtl` with Icarus and vvp. The [test driver](trial.py) uses a separate exact-integer arithmetic oracle, an earliest-issue timestamp per stream and a result queue. It checks ready and valid every cycle, then the stream ID, result and flags at each retirement. Disabling the bypass must fail. The [recorded trial](results.json) checks 6,656 outputs over 12,871 cycles, including random hazards, exponent extremes, idle slots and three reset cancellations. The same testbench passes on the routed zero-delay [gate implementation](../../physical/feedback/gates.txt).

| Independent sums | Issues in 1,024 offered cycles | Fraction of peak issue |
| ---: | ---: | ---: |
| 1 | 256 | 25% |
| 2 | 512 | 50% |
| 3 | 768 | 75% |
| 4 | 1,024 | 100% |

These are round-robin streams of independent recurrences with a continuously ready sink. Drain and reset are outside each issue window. Splitting one dependent FP32 sum into four partial reductions can change rounding. The test does not authorize reassociation or establish an application speedup.

## Physical iterations

[All four cases](../../physical/feedback/variants.txt) use a 1 ns clock in GT2N at one nominal corner. The first three use a 35% initial utilization and 1.5 µm core border. The last uses 45% and 1 µm. In that run the global placer raised the separate density target from 0.65 to 0.70 (GPL-0302). The two-pass cases request a second 10 ps hold margin with global routing estimates. All timings below come from the detailed routes after extraction.

| Hold repair | Cells | Extent, µm | Setup, ps | Hold, ps |
| --- | ---: | --- | ---: | ---: |
| 10 ps | 3,847 | 22.218 × 22.176 | +42.012 | −5.006 |
| 20 ps | 4,239 | 22.218 × 22.176 | +36.212 | −6.366 |
| Two passes | 3,898 | 22.218 × 22.176 | +35.640 | +3.626 |
| Two passes, compact | 3,835 | 18.942 × 18.864 | +42.175 | +5.352 |

The selected compact trial reduces the standalone outline area by 27.48% relative to the larger two-pass trial. It passes the ±5% cell-delay sweep at the same library corner. Only the compact layout is included in full. An independent rerun of [the flow](../../physical/replay.py) reproduced the DEF, Verilog and sweep byte for byte.

## Decision for the chiplet

A matrix region holds 1,024 compact outlines on [layer 153](../../plan/README.md). The larger trial exceeds the available region even before spacing. Four private FP32 sums per slot would add 32 KiB of state per core across 2,048 slots. The base architecture provides 4 KiB for two alternating sets at each pipe output. These are different organizations. The alternative layer cannot be added to the base layout or credited as a verified shared accumulator. A next test should share feedback across a four-product reduction and preserve an explicit arithmetic order.
