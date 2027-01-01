# Does the X288 speedup hold on longer prompts?

**The 12.41% short-prompt gain did not hold across lengths.** On 16 structured tasks, v2.3 decoded 11.74% faster at 128 input tokens and 6.28% faster at 512. The advantage disappeared at 1,024 and 2,048 in the main comparison. All four lengths used the same 48-token output cap.

[Read the report](X288-Context-and-Training-EN.pdf) · [Download the offline explorer](https://raw.githubusercontent.com/LuxuriantTech/X288/main/studies/context24/dashboard.html) · [Audit or repeat the experiments](REPRODUCE.md) · [View the numbers](results/summary.json)

![Change in decode speed by input length with paired intervals and end-to-end throughput](decode.svg)

## What ran

This is a software study on one NVIDIA GeForce RTX 4070 Ti. We compared the v2.2 verification policy port with v2.3 on the same Qwen3-8B weights. The transformer uses W4, its embedding and output matrices use W8, and the attention cache uses 16-bit keys and 8-bit values. The physical accelerator is an NVIDIA GPU. There is no X288 silicon measurement here.

The [original result](../../docs/EXPERIMENT23.md) used 64 short inputs, ranging from 25 to 63 tokens with a median of 38. A previous 256-token experiment allowed longer **outputs**. This time the **inputs** grow. We kept each question and added complete, related records. [Prompt construction](INPUTS.md) and [statistical methods](STATISTICS.md) describe the pairing and scope.

## Primary comparison

Each row pools four rounds per method. Throughput changes use v2.3 divided by the v2.2 W4 policy port, minus one. Higher rates are better. Lower first-token latency and lower joules per output token are better.

| Input tokens | Port tok/s | v2.3 tok/s | Decode change | 95% paired interval | Full stream | Board J/token | Faster tasks |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 128 | 47.60 | 53.18 | +11.74% | +7.69% to +16.18% | +10.89% | -12.03% | 15 / 16 |
| 512 | 45.59 | 48.46 | +6.28% | +2.97% to +9.94% | +5.17% | -6.97% | 13 / 16 |
| 1,024 | 51.92 | 49.51 | -4.64% | -8.27% to -1.03% | -5.72% | +3.02% | 5 / 16 |
| 2,048 | 44.82 | 44.67 | -0.32% | -4.05% to +3.68% | -1.53% | -0.02% | 9 / 16 |

At 2,048 tokens the main estimate was effectively flat. The four decode changes were -13.80%, +3.16%, -1.41%, +11.21%. Across the four lengths the interval estimates resample the 16 task families 10,000 times. They cannot correct for changes in GPU load. Removing the three largest decode-time savings at 2,048 gives -2.92% on the other 13 tasks.

A game was detected at a boundary of **48 of 48 inference windows**. We kept every window. The board counter includes concurrent work and excludes the rest of the PC. These measurements do not establish isolated model energy savings. The new arena held 2,320 positions, up from 512 in the original comparison. The memory planner retained 368 MiB of restored weights, down from 1,008 MiB. The old and new prompt populations differ.

### Why fewer calls can still cost more time

| Input tokens | Calls, port → v2.3 | Mean ms/call, port → v2.3 | First token, ms, port → v2.3 | Board J/token, port → v2.3 |
| ---: | ---: | ---: | ---: | ---: |
| 128 | 573 → 544 | 27.57 → 25.99 | 156.7 → 148.0 | 5.8869 → 5.1784 |
| 512 | 597 → 556 | 27.63 → 27.91 | 279.6 → 276.0 | 6.7663 → 6.2949 |
| 1,024 | 587 → 557 | 24.68 → 27.27 | 417.0 → 453.2 | 6.7914 → 6.9967 |
| 2,048 | 602 → 577 | 27.87 → 29.17 | 812.0 → 837.6 | 9.3595 → 9.3577 |

At 2,048, v2.3 used 4.15% fewer verification calls per pass, but the measured cost per call rose 4.66%. The time before the first token grew to 838 ms on v2.3, roughly 44% of request time. This limits the effect that a faster decode loop alone can have. Time per call includes scheduling and synchronization. It cannot identify a kernel bottleneck in isolation.

## Two checks on the endpoints

| Alternate test | Inputs | Decode at 128 | Decode at 2,048 | Including input at 2,048 |
| --- | ---: | ---: | ---: | ---: |
| [Source excerpts](source24.py), separate windows | 8 files × 2 lengths | +7.34% | +7.53% | +5.35% |
| [Crossover](paired24.py), adjacent requests | 16 tasks × 2 lengths | +5.31% | +3.13% | +2.32% |

The code test asks eight questions about actual X288 implementation files. The crossover is exploratory. We added it after seeing variability in the first round and kept every main measurement. Each input ran on both methods in immediate succession. The second round reversed the order. The crossover uses summed request times, while the separate windows include gaps between requests. The mixed crossover has no per-method energy estimate.

All **704 timed outputs** matched the corresponding 80 scalar greedy references, for 33,792 matching output IDs. That includes 512 primary runs, 64 code runs and 128 crossover runs. The crossover reuses the main inputs. All 64 primary controls reached 48 tokens. All 16 tasks produced different output sequences at 2,048 than at 128. Exact agreement between engines does not score the answers or show how they would finish.

## Can complete training run faster?

We trained a separate **7,626,880-parameter causal decoder** from random weights on project code and documentation. Every run updated all 53 parameter tensors for 640 steps on 1,310,720 next-byte targets. The holdout comprised 24,320 byte targets in four other files. Four seeds gave four paired comparisons in each experiment.

### Attention and optimizer

[Arm A](TRAINING.md) used explicit attention and foreach AdamW. Arm B used scaled dot-product attention and fused AdamW. Across paired seeds, B achieved **1.392× the update rate** and **1.372× the complete-run speed**, including model setup, validation, checkpoint writing and reload. The median board-energy change during updates was -29.33%. The game was present at a boundary of 8 of eight runs.

Median validation loss was 2.3732 for A and 2.3727 for B, in nats per byte. The largest B minus A difference was -0.00003. The preselected upper tolerance of 0.05 was met. All initial-to-final validation losses decreased. Every saved model reproduced its own final weights and loss on reload.

### CUDA graph replay and a fixed loss target

A separate [experiment](GRAPH.md) compared B with a captured step C on fresh models. It scored validation loss every 80 updates. The target was at most 2.0 nats per byte. Times start before initialization. The first successful validation check can lag the actual crossing.

| Path | Target hits | Median seconds to first hit | Median full run, s | Median board J, full run | Median final loss |
| --- | ---: | ---: | ---: | ---: | ---: |
| B, eager | 0 / 4 | missed | 6.593 | 1294.1 | 2.3734 |
| C, replay | 0 / 4 | missed | 5.476 | 1088.3 | 2.3732 |

At least one run missed the target. No paired target ratio is reported. Complete runs reached a median paired ratio of **1.108×** with -8.26% board energy. The game was detected in 8 of eight runs. Final weights were byte-identical across methods in 1 of four pairs. The largest C minus B loss difference was +0.00036 nats per byte.

Exploratory milestones were selected after the first A/B pair and before the graph campaign. They do not replace the 2.0 target.

| Validation loss, nats/byte | Matched pairs | B first check, s | C first check, s | Paired speed ratio |
| ---: | ---: | ---: | ---: | ---: |
| 3.0 | 4 / 4 | 0.911 | 0.872 | 1.080× |
| 2.5 | 4 / 4 | 4.715 | 4.214 | 1.102× |

The full-run ratio uses paired times. It can differ from the ratio of the two column medians. Validation schedules and energy boundaries differ between experiments, so multiplying their speed ratios would be misleading. These results concern this small model and fixed corpus only. We did not train Qwen3-8B or benchmark X288 silicon, data-center GPUs or MLPerf.

## Next controlled experiment

Repeat the frozen inputs on an idle GPU, record the restored-weight budget, and swap the method order as before. Keep the 2,048-token endpoint and the short control in every repetition. Profile the first-token path separately from per-call decode time before choosing a routing rule. A single shared session cannot establish a reliable cutoff.

The [offline dashboard](dashboard.html) works as a standalone file once saved. The [reproduction guide](REPRODUCE.md) lists raw evidence, negative tests and collection commands. The [v2.3.0 tag](https://github.com/LuxuriantTech/X288/tree/v2.3.0) preserves the original study.
