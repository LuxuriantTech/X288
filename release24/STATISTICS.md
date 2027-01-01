# X288 v2.4 inference audit

Use Python 3.11 or later from the repository root. The audit uses the standard library, the local kernel source and the archived evidence. It does not initialize CUDA or load model weights.

```sh
python -B -m unittest release24.test_replay24
python -B release24/replay24.py
```

The second command reads `release24/results/inference.json` and `release24/results/source.json`. To inspect a separate run, pass both paths with `--primary` and `--source`. It prints JSON with `inference`, `source` and `coverage`. The tests use synthetic clock readings with archived decisions, including cases where the candidate loses.

## Matched design

The control is v2.3 (`nova`). The candidate (`v24`) changes prompt processing and keeps the nova decoder. Both arms use the same Qwen3-8B revision, W4 profile and cache allocation. They run in a resident engine. Every request processes its prompt and generates at most 48 output IDs under the same stop rule.

| Cohort | Families | Exact input lengths in IDs | Paired rounds | Timed windows | Timed requests |
| --- | ---: | --- | ---: | ---: | ---: |
| Main | 16 | 128, 512, 1,024, 2,048 | 4 | 32 | 512 |
| Source excerpts | 8 | 128, 2,048 | 2 | 8 | 64 |

One window contains a single arm at a single length and visits each family once. The historical schedules determine length order, arm order and the request permutation. The former vector slot now runs nova, and the former nova slot runs v24. Both arms receive the same request order in each pair. The audit uses **fresh timings for both arms**. The historical runs supply fixed prompts and a comparison for generated IDs.

## What replay establishes

The audit verifies the pinned input manifests, historical record hashes, model revision, proposal tables, kernel source digest, optimizer metadata and memory ranges. It checks every fresh scalar sequence against the corresponding archived scalar sequence. Then it checks every measured output against the fresh reference and replays all dispatches with the nova rule. The two measured arms must agree on every dispatch, including proposal width, overlap and commit count. A missing request, changed schedule, invalid stop, overlapping energy interval or failed timing check rejects the run. The same runtime metadata and a monotonic counter must span both cohorts.

Each window must record the monitored process as absent at both boundaries. The idle admission check and runtime monitor have their own audit. Sampling cannot rule out all background activity. Trace replay uses the accepted IDs as the verifier predictions. It cannot reconstruct logits, prove equality to higher-precision inference, establish answer quality or independently authenticate device activity.

## Reading the summary

Each cohort contains `lengths` and `pooled`. Each group reports `methods.nova`, `methods.v24`, `delta`, `rounds` and `tasks`. Percent changes equal 100 × (v24 / nova − 1). Negative values favor the candidate for latency and energy. Positive values favor it for throughput. No performance threshold filters the evidence.

| Field | Computation |
| --- | --- |
| `ttft_ms` | Mean request time through the synchronized first output ID |
| `decode_tps` | Output IDs after the first per request, divided by summed decode seconds |
| `request_tps` | All generated IDs divided by summed request wall seconds |
| `e2e_tps` | All generated IDs divided by summed timed window seconds |
| `j_per_id` | Sum of complete board counter increments in joules divided by all generated IDs |
| `mean_wall_ms` | Mean elapsed request time including finalization |
| `p95_wall_ms`, `p95_ttft_ms` | Nearest-rank 95th percentiles over individual requests |

Output counts include an EOS marker if emitted. The request walls include prefill, decoding and finalization. Window walls also include time between requests. Setup, compilation, tokenization, scalar controls and gaps between windows stay outside the measured stream. Every time in microseconds must round-trip to integer nanoseconds. Stage times may not exceed their request wall in total, and summed request walls may not exceed the window wall.

Totals are pooled before taking ratios. Pooled results combine all lengths within the same cohort and preserve its actual request counts. The two cohorts remain separate. The top-level `coverage` adds counts only. Counts of tokens, EOS and changed outputs at group level describe one pass. Each method reports ID counts across its measured repetitions and deterministic dispatch counts for one pass. Changes in length or output compare each scalar answer with that family's 128-ID answer. The board counter covers the full device during each window. No energy is assigned to individual prompts.

## Paired uncertainty and sensitivity

The audit draws 10,000 bootstrap samples per cohort. Each sample draws as many families as the cohort contains, with replacement from sorted family names. Seeds are 240132 for the main cohort and 240133 for source excerpts. A selected family carries both arms, every round and all input lengths. Each draw recomputes the pooled first-token time change, request throughput change and decode throughput change. Intervals use the 2.5th and 97.5th percentiles, linearly interpolated at positions p × (sample count − 1).

At longer lengths, `ttft_vs128_pp` subtracts the 128-ID first-token percentage change from the current percentage change. Its interval uses the same paired draws at both lengths. `request_vs128_pp` does the same for request throughput, and `vs128_pp` for decode throughput. These contrasts use percentage points. The `request_ci95` interval applies to request walls. Full-window throughput and board energy have round-by-round comparisons only.

A task wins when its summed time is strictly lower for v24. The fields `ttft_wins`, `request_wins` and `wins` refer to first-token, full-request and decode times. For each measure, rank families by signed time saved (nova minus v24), with family name breaking ties. Remove the largest three savings and recompute the pooled percentage change on the remainder. The corresponding fields are `ttft_drop3_pct`, `request_drop3_pct` and `drop3_pct`. A top-three share divides their signed savings by net savings. It can exceed 100% when other families regress and is null when net savings are nonpositive.

These are descriptive sensitivity checks on selected workloads. The intervals reflect the family mix. They cannot capture all clock drift, thermal changes, board sharing or variation across machines. The measurements do not establish training performance or performance of a proposed chip.
