# X288 v2.5 inference statistics

Run the offline audit from the repository root with Python 3.11 or later. No GPU, model weights, network access or third-party packages are required.

```sh
python -B -m unittest release25.test_replay25
python -B release25/replay25.py
```

The audit reads `release25/results/inference.json`. Use `--input PATH` to audit another complete record. It prints a JSON summary and does not modify the evidence. The tests use artificial timing data with archived token traces.

## Matched evaluation

Both arms process each input from the beginning with a resident Qwen3-8B W4 engine, no prefix reuse and a 48-ID output budget. Each window runs one arm at one input length and visits all families in a cohort. Both arms see the same inputs in the same order within each pair. The second round reverses the order of the five cohort and length combinations and swaps which arm runs first. The engine capacity is 8,464 positions.

| Cohort | Families | Formatted input IDs | Scalar controls | Windows | Measured requests |
| --- | ---: | --- | ---: | ---: | ---: |
| `structured` | 16 | 1,024 and 2,048 | 32 | 8 | 128 |
| `source` | 8 | 2,048 | 8 | 4 | 32 |
| `long` | 6 | 4,096 and 8,192 | 12 | 8 | 48 |
| Total | 30 | | 52 | 20 | 208 |

The comparison uses fresh v2.4 and v2.5 measurements. The earlier release supplies frozen input and output checks only. The two 2,048-ID rows describe different tasks. Keep the cohorts separate when interpreting performance.

## What the verifier checks

The audit verifies the pinned v2.4 records, model revision, proposal tables, workload and schedule. It compares each fresh scalar result with its historical IDs. Every measured response must match its fresh reference. Both arms use the nova policy. The CPU replay checks stopping, accepted history, suffix match length, verification width and committed IDs. It also checks dispatch equality across arms and repetitions. These checks cover the recorded greedy path. They cannot establish agreement with a higher-precision model, answer quality or equality of every model logit.

The optimizer checks use four distinct graph lengths. They cover kernel source digests, graph counts, matrix restorations, final-layer geometry and cache accounting. The audit reconstructs the baseline and additional FP16 matrices in layer order from the 8B dimensions. It excludes already cached matrices and applies the additional byte budget and free-memory reserve. The extra allocation is reported separately from the baseline cache.

The embedded decode calibration must match the measured device and engine capacity. The verifier checks the kernel digest, width and split coverage, recorded equality of cache and attention output digests and the choice recomputed from per-plan timings. The summary retains the selected plan for each length and width in `runtime.decode`. Full calibration measurements stay in the raw record.

The audit checks elapsed times at nanosecond precision. Stage durations must fit inside each request and summed request times must fit inside each window. Whole-board energy counters must advance without overlap across the entire interleaved schedule. A positive monitored-process flag at either boundary rejects the run. Idle admission and monitoring have separate evidence. Sampling cannot exclude every competing workload or independently authenticate the hardware.

## Reading the result

Each cohort contains `lengths` and `pooled`. Each group reports `methods.v24`, `methods.v25`, `rounds`, `tasks` and `delta`. The top-level `coverage` adds counts across cohorts. The `runtime` object records the configuration used by all three.

`runtime.setup_seconds` records two successive graph construction intervals after model loading. The second includes candidate module setup, decode bank preparation and additional cache allocation. They share resources and run in a fixed order. These durations cannot predict independent cold starts.

All percentage changes equal 100 × (v2.5 / v2.4 − 1). Negative values favor v2.5 for time and energy. Positive values favor v2.5 for throughput. Totals are pooled before taking ratios. No minimum gain filters the results.

| Field | Definition |
| --- | --- |
| `ttft_ms` | Mean time through the synchronized first output ID, in milliseconds |
| `decode_tps` | Output IDs after the first ID per request, divided by summed decode seconds |
| `request_tps` | All output IDs divided by summed request wall seconds |
| `e2e_tps` | All output IDs divided by summed window wall seconds, including gaps between requests in each window |
| `j_per_id` | Sum of complete board counter increments in joules divided by all output IDs |
| `mean_wall_ms` | Mean request wall time including prefill, decode and finalization |
| `p95_wall_ms`, `p95_ttft_ms` | Nearest-rank 95th percentiles over individual requests |

Output counts include an EOS marker when generated. Setup, calibration, graph capture, tokenization, warmups, scalar references and gaps between windows are outside the measured stream. Energy covers all board activity in each window. The audit assigns no energy to individual tasks.

Group counts of output IDs, stops and changed answers describe one pass. Each method reports ID counts across its measured repetitions and deterministic dispatch counts for one pass. Within a family, output length and ID changes compare with its shortest input. Comparing different lengths can change generated work as well as prompt processing.

## Paired intervals and sensitivity

Each cohort uses 10,000 bootstrap samples. Seeds are the schedule seed plus one for structured inputs, plus two for source excerpts and plus three for long inputs. Draw as many families as the cohort contains, with replacement from sorted family names. Each draw keeps both methods, both rounds and every available length of a selected family together. Recompute the changes in mean first-token time, request throughput and decode throughput from the sampled totals. The endpoints interpolate the ordered estimates at positions 0.025 and 0.975 times the last zero-based index.

At the longer length, the change in percentage points subtracts the short-input percentage change from the long-input percentage change. Its interval uses differences from the same paired draws. The short reference is 1,024 IDs for `structured` and 4,096 for `long`. Source excerpts have one length. The `request_ci95` interval covers request walls. Full-window throughput and board energy have round-level comparisons only.

A win requires lower total time for one family over both rounds. The fields `ttft_wins`, `request_wins` and `wins` apply to first-token, request and decode times. For each measure, rank families by signed time saved (v2.4 minus v2.5), breaking ties by family name. Drop the largest three savings and recompute the pooled change on the remainder. The corresponding fields are `ttft_drop3_pct`, `request_drop3_pct` and `drop3_pct`. The top-three share divides the three largest signed savings by net savings. It can exceed 100% if other families regress. It is null for nonpositive net savings.

These descriptive checks quantify sensitivity to the selected tasks. They do not account for all thermal drift, differences across machines, repeated comparisons or changes in background load. The inference measurements establish no training gain or performance of a proposed chip.
