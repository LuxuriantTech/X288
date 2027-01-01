# Context sweep statistics

Run both commands from the X288 source root with Python 3.11 or later. These checks use the standard library and the archived evidence. They do not load model weights.

```sh
python -B -m unittest studies.context24.test_analysis24
python -B studies/context24/analysis24.py --input studies/context24/results/inference.json
```

The second command prints the inference summary as JSON. The tests construct synthetic examples in memory, including negative savings, unequal output lengths, a first-token stop, and deliberately corrupted records.

## Pairing and checks

Each of 16 families contributes one formatted input at each of 128, 512, 1,024 and 2,048 IDs. The 48-ID output budget includes the first generated ID and any stop marker. Each pair compares the v2.2 W4 policy port (`vector`) with v2.3 (`nova`) on identical input and request order. Each arm gets one 16-request window per length per round. Four rounds yield 32 windows, 512 timed requests and 64 separate scalar references. The inference runner rotates length order and balances which arm runs first.

The audit checks the pinned model revision, configuration, input manifest, both draft tables, family membership, input lengths, schedule, counter ordering and timing boundaries. It replays every scalar and measured trace with `trace23.verify`. Replay checks the accepted history, dispatch width, suffix overlap, committed count and stopping rule. Each measured ID sequence must also equal its scalar reference. These tests establish internal consistency with the recorded W4 greedy run. They cannot establish agreement with a higher-precision model, answer quality or hardware provenance.

## What each number means

Within each length, the summary pools measured totals over all four rounds, then takes ratios. The `rounds` entries use the same formulas on individual pairs. All changes in percent are 100 times the ratio of nova to vector minus 100. A negative change in time or energy means less was used.

| Field | Calculation |
| --- | --- |
| `decode_tps` | Output IDs after the first ID of each request, divided by summed decode seconds |
| `ttft_ms` | Arithmetic mean time through the synchronized first ID, in milliseconds |
| `request_tps` | All output IDs divided by summed request wall seconds |
| `e2e_tps` | All output IDs divided by summed window wall seconds, including gaps between requests |
| `mean_wall_ms`, `p95_wall_ms` | Mean and nearest-rank 95th percentile of request wall times |
| `j_per_id` | Sum of end minus start board counter readings in millijoules, divided by 1,000 and by all output IDs |

Request wall time includes prefill, decode and finalization. Each recorded stage duration must round-trip to integer nanoseconds. Stage times may sum to less than the request wall and request walls may sum to less than the window wall. The audit rejects either sum exceeding its enclosing measurement. Setup, tokenization, warmup and scalar controls are outside the measured windows.

The length-level counts `tokens`, `decode_ids` and `eos` refer to a single pass of 16 requests. The method-level ID counts cover every timed repetition in the corresponding group. Deterministic dispatch counts, including the `widths` histogram in order 1, 2, 4, 8, describe one pass. A stop on the last allowed ID counts as EOS. A first-ID stop has no individual decode throughput and cannot earn a decode win. `changed_lengths` and `changed_outputs` compare scalar responses with the 128-ID member of the same family. Different generated work can contribute to changes across lengths.

## Uncertainty and sensitivity

The paired percentile bootstrap uses 10,000 draws with seed 240132. Each draw selects 16 family indices with replacement from sorted family names. It keeps both arms, all four rounds and all lengths of each selected family together. For each draw the audit recomputes pooled throughput and mean first-token time changes. The endpoints interpolate the ordered estimates at positions 0.025 and 0.975 times the last zero-based index. Undefined ratios are reported as null. The `vs128_pp` contrast subtracts the decode percentage change at 128 IDs from that at the current length. Its interval uses differences from the same paired draws.

These intervals describe sensitivity to the observed mix of tasks. They do not measure independent machine runs or adjust for multiple comparisons, temperature, clock drift or concurrent GPU activity. The `request_ci95` interval covers throughput based on request walls. Full-window throughput and board energy are reported by round without allocating shared overhead or energy to individual tasks.

A win requires strictly lower summed decode time for a family. Savings equal vector time minus nova time, including regressions. For `drop3_pct`, rank the families by signed savings from highest to lowest, break ties by family name and recompute pooled decode throughput change on the remaining 13. This is a sensitivity check chosen using observed performance. `top3_share_pct` divides the three largest signed savings by net savings when positive. It can exceed 100% when other families offset part of the gains. The share is null when net savings are zero or negative.

The board counter includes prefill, decoding and any competing work on the device. It cannot isolate X288 or measure the whole computer. If monitoring is enabled, `game_windows` counts windows with the monitored process present at either boundary. Boundary checks cannot measure utilization or exclude activity between checks. All windows remain in the analysis.

## Two separate checks

The [source-code check](source24.py) uses the start of eight public files in this repository. For each file, the question stays fixed as the excerpt grows from 128 to 2,048 formatted tokens. The second round reverses length order and the order of the two methods. A new set of 16 scalar responses serves as the reference for 64 timed requests. Statistics use the same denominators as the main study, with two repetitions and eight files. The paired resampling seed is 240133. The file selection limits generalization to other codebases.

The [request-level crossover](paired24.py) is exploratory. We added it after seeing load variation during the first round, before completing the main experiment. It reuses all 16 task families at both endpoints. Each method immediately follows or precedes the other on the same input. Eight families start with each method at each length, then every family reverses that order in round two. A seeded shuffle changes the order of families. There are 128 further timed responses, checked against the first experiment's scalar outputs and verifier traces. The paired resampling seed is 240134. Request throughput includes the first generated token and divides all generated IDs by the sum of request durations. Every window mixes both methods, so this check has no by-method board-energy or window-throughput estimate. Its outputs count toward parity, without adding any independent tasks.

## Interpreting verifier counts

A dispatch is one iteration of the greedy verification loop after the first token. The auditor reconstructs the proposal and number of committed tokens at each iteration and checks that repeated traces agree. Mean milliseconds per dispatch divide total decode time by all calls in all repetitions. This includes the host controller, synchronization and time waiting for GPU work. It is not a kernel-only latency measurement. All methods must emit the same IDs for a given input, but the model can emit different content at different input lengths.

The original short-prompt record used a smaller 512-position arena. The new arena holds 2,320 positions. The available memory at startup also affected the number of cached matrices. Workload, date, process load and these runtime differences all constrain historical comparisons. No test isolates the effect of length with every other factor fixed across sessions.
