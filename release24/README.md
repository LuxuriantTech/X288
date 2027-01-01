# X288 v2.4.0 • Long prompts and full training

[Engineering report](X288-v2.4.0-EN.pdf) · [Download the interactive explorer](https://github.com/LuxuriantTech/X288/releases/download/v2.4.0/X288-v2.4.0-Demo.html) · [Reproduction guide](REPRODUCE.md) · [Machine-readable results](results/summary.json)

**Independent prompts.** For the 16 structured tasks at 2,048 input tokens, mean time to the first token changed from 466.39 to 463.48 ms (-0.62%). Throughput for the complete stream changed by -0.66% and board energy per generated token by -0.28%. Across eight code excerpts of the same length, first-token latency changed by -0.47%. The decoder is unchanged. At 2,048 tokens the paired 95% interval for the structured tasks runs from -2.35% to +0.90%. The interval includes zero, and the result changes sign when the three largest savings are removed. A general speedup at this length is unproven.

**Longer code reviews.** Across six multi-file tasks, full-stream throughput fell by 2.83% at 4,096 tokens and rose by 0.35% at 8,192. Neither length showed a consistent first-token improvement across tasks. These tests run the engine directly. The chat API accepts up to 2,048 input tokens.

**Repeated documents.** Four questions per file gave a 75% hit rate. With a private 648 MiB buffer, average first-token latency changed by -42.67% and complete-stream throughput by +24.10%, including the first request for each file. Board energy per output token changed by -18.45%. Each new question still generates an answer from scratch.

**Full training.** All 7,626,880 parameters of a separate byte-level decoder trained from scratch. Median paired speed improved by 1.73% at 640 updates and 2.13% at 1,280. Board energy fell by 4.17% and 3.15%, respectively. All eight pairs met the final validation loss tolerance of +0.05 nats per byte.

## Independent requests

A single Qwen3-8B instance on a NVIDIA GeForce RTX 4070 Ti serves both paths. Each request starts with an empty attention cache. Both paths use the same W4 weights, K16/V8 cache representation, draft table, greedy decisions and 48-token output cap. The [prefill implementation](PREFILL.md) changes weight unpacking and the initial cache write. It trims three projections after the last full attention operation for inputs of at least 512 tokens. The model still reads the full prompt. Neither path retrieves a previous answer.

The arrows read from v2.3 to v2.4. Lower first-token time and lower joules per output token are better. Higher throughput is better. First-token time starts with token IDs in memory and ends when the first token is available. Stream throughput divides all emitted IDs by total timed window seconds. Decode throughput excludes the first ID and prefill. The timing excludes model loading, graph setup, chat formatting and networking.

![First-token latency by input length and workload](first-token.svg)

### Sixteen structured tasks

| Input | First token, ms | Change | 95% paired interval | Stream, tokens/s Δ | Decode, tokens/s Δ | J/token Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | 81.78 → 80.01 | -2.16% | -3.47% to -0.74% | +1.86% | +1.81% | -0.94% |
| 512 | 149.89 → 147.43 | -1.64% | -2.89% to -0.48% | +0.57% | +0.24% | -0.61% |
| 1,024 | 251.92 → 253.63 | +0.68% | -1.15% to +2.49% | -1.59% | -2.03% | 0.00% |
| 2,048 | 466.39 → 463.48 | -0.62% | -2.35% to +0.90% | -0.66% | -1.71% | -0.28% |
| Pooled | 237.49 → 236.14 | -0.57% | -1.70% to +0.47% | -0.17% | -0.51% | -0.40% |

### Eight source-code tasks

| Input | First token, ms | Change | 95% paired interval | Stream, tokens/s Δ | Decode, tokens/s Δ | J/token Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | 79.55 → 78.31 | -1.56% | -4.61% to +0.75% | +0.55% | +0.41% | +0.04% |
| 2,048 | 469.31 → 467.10 | -0.47% | -2.65% to +1.88% | -0.39% | -1.00% | -0.18% |
| Pooled | 274.43 → 272.71 | -0.63% | -2.75% to +1.53% | -0.05% | -0.36% | -0.10% |

### Sensitivity to the task mix

| Cohort | Faster families | After removing three | p95 first token, ms | Stream, tokens/s | J/token |
| --- | ---: | ---: | ---: | ---: | ---: |
| Main 128 | 13/16 | -1.31% | 92.33 → 88.31 | 85.23 → 86.82 | 3.092 → 3.063 |
| Main 512 | 12/16 | -0.67% | 164.56 → 165.37 | 73.30 → 73.71 | 3.670 → 3.647 |
| Main 1,024 | 6/16 | +2.00% | 282.66 → 285.71 | 63.09 → 62.09 | 4.243 → 4.243 |
| Main 2,048 | 10/16 | +0.44% | 508.65 → 533.55 | 46.71 → 46.40 | 5.692 → 5.676 |
| Code 128 | 6/8 | +0.57% | 95.00 → 81.05 | 76.26 → 76.69 | 3.574 → 3.575 |
| Code 2,048 | 4/8 | +1.58% | 484.72 → 509.02 | 42.92 → 42.75 | 6.191 → 6.179 |

The first numeric column counts families with lower total first-token time. The next shows the latency change after removing the three families with the largest time savings. At 2,048 tokens the relative changes in first-token time were +0.67%, -2.20%, +0.69%, -1.65% by round. After excluding the three largest time savings, the estimate was +0.44%. Each paired 95% interval uses 10,000 resamples of task families, keeping rounds and lengths together. This describes the observed task mix. It cannot quantify run-to-run variation on a different GPU. See [the statistical protocol](STATISTICS.md).

Across both cohorts, 576 timed responses and 27,648 generated IDs agreed exactly with 80 fresh scalar controls. These controls also matched the earlier study. The [ten loopback API checks](results/api.json) cover request validation, math formatting, repeated shapes and answers at all four lengths. No answer-quality score follows from matching a control.

## Beyond the local API limit

| Input | First token, ms | Change | 95% paired interval | Stream, tokens/s Δ | Decode, tokens/s Δ | J/token Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4,096 | 952.94 → 953.96 | +0.11% | -5.24% to +4.83% | -2.83% | -6.85% | +0.60% |
| 8,192 | 2,009.12 → 1,988.59 | -1.02% | -2.80% to +0.55% | +0.35% | -1.26% | -0.99% |

Six multi-file review tasks use the same question at both lengths, with the question after the source. All 48 timed responses and 2,304 generated IDs matched 12 fresh controls. Both methods use the same 8,464-position allocation. It changes memory use relative to the primary study. Each input length has two rounds. The family sample is small and the intervals do not capture device drift. See the [extension design](LONG.md), [formatted inputs](long-inputs.json) and [raw measurements](results/long.json).

## Questions about the same document

This separate comparison keeps the v2.3 prefill as the base. The first request for a file stores QKV projections for 1,536 exact tokens in a single private slot. Three different questions then reuse them. Each request still processes the final 512 tokens and runs full attention. This experiment neither combines the two optimizations nor tests unrelated prompts at an assumed hit rate.

| Metric | Independent v2.3 | Document session | Change |
| --- | ---: | ---: | ---: |
| First request, ms | 477.989 | 471.083 | -1.44% |
| Following questions, ms | 477.766 | 208.218 | -56.42% |
| All first tokens, ms | 477.821 | 273.934 | -42.67% |
| Stream, tokens/s | 45.243 | 56.146 | +24.10% |
| Decode, tokens/s | 80.620 | 80.916 | +0.37% |
| J/output token | 5.810 | 4.739 | -18.45% |

The reuse arm includes 16 builds and 48 hits. Its complete-window throughput changes by round were +24.59% and +23.61%. Across both arms, all 128 timed responses matched 32 fresh controls. This cache is intended for a single trusted session. The HTTP demo keeps it disabled. See [the document protocol](DOCUMENTS.md) and [input IDs](documents.json).

## Training every parameter

The baseline C replays one update at a time. D replays five successive updates together and keeps residual activations and LayerNorm views in BF16 during training. Both preserve FP32 master parameters and optimizer state. Four paired seeds use the same samples and initialization per pair. They retain the same batch size, update count and validation schedule. The longer run repeats the schedule from the beginning with another 640 updates appended.

| Updates | Run time C → D, s | Paired speed | Faster | Board J, C → D | Board energy Δ | Final NLL, C → D | Worst Δ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 640 | 3.472 → 3.319 | 1.017× | 4/4 | 644.2 → 614.4 | -4.17% | 2.3736 → 2.3677 | +0.0062 |
| 1,280 | 6.675 → 6.512 | 1.021× | 4/4 | 1,281.9 → 1,240.5 | -3.15% | 1.8454 → 1.8424 | +0.0162 |

Each time covers model and optimizer setup, graph capture, training, validation, checkpoint write and reload. The same complete interval supplies board energy. Arm values are medians. Ratios and energy changes are medians of the four paired comparisons. Loss is the negative log-likelihood per held-out byte, in nats. The worst change is D minus C for the pair with the largest signed difference. A positive change is worse. The tolerance checks the final loss on each of four seeds. It does not imply identical learned weights or equivalent quality outside the held-out files.

| Updates | NLL target | C reached | D reached | Both reached | Time ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| 640 | 2.5 | 4/4 | 4/4 | 4/4 | 1.019× |
| 640 | 2.0 | 0/4 | 0/4 | 0/4 | n/a |
| 1,280 | 2.5 | 4/4 | 4/4 | 4/4 | 1.018× |
| 1,280 | 2.0 | 4/4 | 4/4 | 4/4 | 1.024× |

Each threshold uses the first qualifying validation check, observed every 80 updates. A ratio is available only when both arms qualify in every pair. Across the two budgets, 0 of eight pairs finished with identical parameter digests. All 53 trainable tensors changed in each run. The data are 39 X288 files and four separate evaluation files comprising 24,320 validation targets. This test trains a small byte decoder from random initialization. It does not train Qwen3-8B. [Training protocol and limits](TRAINING.md)

## Repeating the earlier comparison

The original 12.41% result compared v2.3 with the v2.2 W4 policy on 64 short prompts. Here we repeat the [longer-input study](../studies/context24/README.md) using those two software paths. These numbers **exclude** v2.4. The shared run had a game open. All new campaigns passed a quiet admission check with the game closed.

| Tokens | Prior shared run | Repeat, decode Δ | 95% paired interval | Repeat, stream Δ | Repeat, J/token Δ |
| --- | ---: | ---: | ---: | ---: | ---: |
| 128 | +11.74% | +7.07% | +3.83% to +10.56% | +6.91% | -8.02% |
| 512 | +6.28% | +7.81% | +4.83% to +11.33% | +6.54% | -8.94% |
| 1,024 | -4.64% | +4.40% | +1.15% to +7.61% | +3.47% | -5.60% |
| 2,048 | -0.32% | +4.53% | +2.38% to +6.94% | +3.20% | -4.67% |

At 2,048 tokens, changing the order to alternate arms for each request gave +2.82% in decode throughput. The separate code test gave +5.49%. The restored-weight buffer also differed between the shared and quiet runs. The difference between sessions cannot be attributed to the game alone. The repeat includes 704 timed responses, separate from the 752 new comparisons.

## What the archive can verify

- [Five admission records](results/idle.json) cover 1,116 checks of the monitored process. Each campaign began after six consecutive readings at or below 12% utilization and 65 W with at least 8,500 MiB free. Desktop activity can continue. The cumulative GPU counter includes all board activity and excludes other host energy.
- [Structured requests](results/inference.json), [source excerpts](results/source.json), [changing questions](results/prefix.json) and [the historical repeat](results/replication) preserve orders, IDs, trajectories, timing and counter readings.
- [640 updates](results/training.json) and [1,280 updates](results/extended.json) include losses, sampled-input digests, optimizer checks and checkpoint verification. Original weights, local model files and training checkpoints are excluded from this release.
- [Run the offline audit](REPRODUCE.md) to recompute the tables or start a separate local campaign. The current [hardware studies](../hardware/README.md) contain no measurements from fabricated X288 silicon. No MLPerf, Blackwell or Vera Rubin result is claimed.
