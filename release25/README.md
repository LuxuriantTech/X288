# X288 v2.5.0 | Independent prompts and full training

[Engineering report](X288-v2.5.0-EN.pdf) · [Interactive results](https://github.com/LuxuriantTech/X288/releases/download/v2.5.0/X288-v2.5.0-Demo.html) · [Reproduction guide](REPRODUCE.md) · [Machine-readable summary](results/summary.json)

## Independent prompts

Each request starts at position zero. The two versions share a resident Qwen3-8B model, 4-bit transformer weights, a K16/V8 cache format and a budget of 48 output IDs. There is no cross-request prefix reuse. All 52 prompts reached the 48-ID limit before a stop marker. All 208 timed responses (9,984 output IDs) matched the 52 fresh scalar controls. This tests greedy token identity on these inputs. It does not evaluate answer quality.

| Task | Input IDs | First token, ms | Time change | Decode rate | Stream rate | J/output ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Structured | 1,024 | 240.49 → 241.23 | +0.31% | +0.03% | -0.08% | -1.05% |
| Structured | 2,048 | 471.46 → 459.09 | -2.62% | +5.73% | +4.35% | -2.62% |
| Source | 2,048 | 484.53 → 479.28 | -1.08% | +3.00% | +2.21% | -2.21% |
| Review | 4,096 | 958.97 → 921.39 | -3.92% | +9.31% | +6.09% | -3.63% |
| Review | 8,192 | 1,963.15 → 1,923.54 | -2.02% | +13.20% | +5.11% | -4.01% |

Values run from v2.4 to v2.5. Lower time and energy are better. Higher throughput is better. The stream includes prefill, generation and gaps within a timed window. The decode rate excludes the first ID. Board energy covers a whole window and excludes host power.

![Change in mean first-token time and paired intervals](first-token.svg)

At 4,096 input IDs, first-token time changed by -3.92%. The paired 95% interval was -7.14% to -0.84%. The interval lies below zero. After dropping the three families with the largest time savings, the change was -0.36%. At 8,192 input IDs, first-token time changed by -2.02%. The paired 95% interval was -2.90% to -1.07%. The interval lies below zero. After dropping the three families with the largest time savings, the change was -1.05%.

At 8,192 IDs, all six families decoded faster. The three largest contributions accounted for 62.71% of the total decode time saved. Removing those three leaves a decode rate change of +9.50%. At 4,096 IDs the corresponding share and remaining gain were 74.67% and +5.15%. These calculations remove families by decode savings. The first-token check ranks them separately.

| Task | Input IDs | Decode IDs/s | Stream IDs/s | Board J/output ID | Request wall, ms | p95 first token, ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Structured | 1,024 | 94.99 → 95.02 | 65.27 → 65.22 | 4.143 → 4.099 | 735.36 → 735.94 | 253.44 → 255.49 |
| Structured | 2,048 | 80.89 → 85.52 | 45.60 → 47.58 | 5.647 → 5.499 | 1,052.65 → 1,008.79 | 499.13 → 490.38 |
| Source | 2,048 | 67.97 → 70.00 | 40.81 → 41.71 | 6.196 → 6.059 | 1,176.19 → 1,150.80 | 568.64 → 553.59 |
| Review | 4,096 | 74.86 → 81.83 | 30.25 → 32.09 | 8.053 → 7.761 | 1,586.91 → 1,495.83 | 1,013.94 → 984.90 |
| Review | 8,192 | 57.32 → 64.88 | 17.25 → 18.13 | 14.316 → 13.742 | 2,783.25 → 2,648.01 | 2,096.40 → 2,059.46 |

The next table pairs the two rounds by prompt family. “Faster families” counts lower total first-token time, and “Drop top three” recomputes that change after removing the three largest signed savings. The interval uses 10,000 paired family resamples. Full-stream and energy comparisons have only two windows per version in each row.

| Task | Input IDs | Faster families | First token, 95% interval | Drop top three | Decode, 95% interval | Stream changes by round |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Structured | 1,024 | 5/16 | -0.24% to +0.82% | +0.72% | -0.62% to +0.65% | -0.19% / +0.03% |
| Structured | 2,048 | 13/16 | -4.18% to -1.10% | -1.52% | +3.77% to +7.93% | +4.80% / +3.90% |
| Source | 2,048 | 4/8 | -4.22% to +2.16% | +2.29% | +0.19% to +5.72% | +1.83% / +2.62% |
| Review | 4,096 | 5/6 | -7.14% to -0.84% | -0.36% | +5.89% to +12.46% | +9.79% / +2.37% |
| Review | 8,192 | 6/6 | -2.90% to -1.07% | -1.05% | +9.51% to +17.90% | +4.38% / +5.83% |

The two sets of 2,048-ID inputs contain different work. Do not treat them as independent measurements of one task. The [statistical protocol](STATISTICS.md) defines all denominators, including stop markers. The [inference traces](results/inference.json) preserve the complete scalar and timed outputs for [offline replay](replay25.py).

## Work on the GPU

The new prefill path assigns one warp to each query or key head and processes four adjacent activation elements together. This run held 4 additional immutable matrices in 272 MiB of GPU memory. The decoder writes keys and values directly into the cache. Synthetic preflight measurements selected a grouped attention layout for 11 of 12 length and width combinations. The proposal and acceptance rules stay fixed.

The [prefill note](PREFILL.md) describes the arithmetic and memory reserve. The [attention note](DECODE.md) explains the 2% margin and layout checks. These medians time the partial attention kernel alone. The comparison above includes the rest of the model.

| Input IDs | Width | Reference, µs | Two heads, µs | Four heads, µs | Selected |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 2 | 13.18 | 13.44 | 13.24 | original |
| 1,024 | 4 | 21.76 | 22.02 | 18.74 | group4 |
| 1,024 | 8 | 37.98 | 39.10 | 32.83 | group4 |
| 2,048 | 2 | 21.82 | 22.02 | 18.52 | group4 |
| 2,048 | 4 | 38.18 | 38.34 | 32.60 | group4 |
| 2,048 | 8 | 77.47 | 70.75 | 58.99 | group4 |
| 4,096 | 2 | 39.04 | 39.36 | 32.93 | group4 |
| 4,096 | 4 | 69.70 | 70.10 | 66.53 | group4 |
| 4,096 | 8 | 155.94 | 132.48 | 139.81 | group2 |
| 8,192 | 2 | 73.34 | 73.59 | 61.50 | group4 |
| 8,192 | 4 | 132.06 | 132.09 | 112.80 | group4 |
| 8,192 | 8 | 251.58 | 251.97 | 210.52 | group4 |

## Full training

Every run updates all 7,626,880 parameters of a separate byte decoder from a new initialization through a reloaded checkpoint. D runs the v2.4 pipeline. E batches validation, combines transfers and changes checkpoint loading. The optimizer, update graph, examples and validation schedule stay fixed. Reported speed ratios are medians of four paired D/E times at each budget. Energy changes use the same pairs. These are complete run times. They cannot isolate gradient compute or predict the cost of training Qwen3-8B.

| Updates | Median time, s | Speed ratio | Faster pairs | Median GPU J | Paired energy change | Final loss, nats/byte |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 640 | 3.603 → 3.392 | 1.0605× | 4/4 | 646.9 → 620.3 | -2.84% | 2.36705 → 2.36715 |
| 1,280 | 6.392 → 6.133 | 1.0455× | 4/4 | 1,219.2 → 1,168.4 | -4.03% | 1.85107 → 1.84215 |

Across eight pairs, 2 had identical final weight digests, 2 had identical optimizer moment digests and 2 had identical training loss traces. Both budgets met the final loss tolerance of +0.05 nats per byte. The largest paired increase was +0.0020893 nats per byte. Peak allocation rose from 295 to 627 MiB in the longer runs. All four longer pairs reached 2.0 nats per byte, with a median time ratio of 1.0248×.

| Updates | Peak allocation, MiB | Checkpoint time, s | Energy wins | Largest scorer difference | Time ratio range |
| --- | ---: | ---: | ---: | ---: | ---: |
| 640 | 273.5 → 607.8 | 0.154 → 0.117 | 4/4 | 9.79e-08 | 1.038× to 1.085× |
| 1,280 | 295.2 → 627.1 | 0.140 → 0.104 | 4/4 | 1.19e-07 | 1.029× to 1.055× |

A target time is measured at the first qualifying validation check. Each arm needs all four hits for a median. A paired ratio requires four matches. An unreached target stays blank as n/a.

| Steps | Target | D hits | E hits | Median time D, s | Median time E, s | Paired ratio |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 640 | 2.5 | 4 | 4 | 2.501 | 2.479 | 1.016 |
| 640 | 2.0 | 0 | 0 | n/a | n/a | n/a |
| 1280 | 2.5 | 4 | 4 | 2.383 | 2.319 | 1.030 |
| 1280 | 2.0 | 4 | 4 | 5.163 | 5.041 | 1.025 |

The [training protocol](TRAINING.md) explains the scorer tolerance, final checkpoint and 24,320 held-out targets. The [640-update](results/training.json) and [1,280-update](results/extended.json) traces include per-seed losses and step schedules.

## Sampling and scope

Each phase passed six quiet samples on the same NVIDIA GeForce RTX 4070 Ti with driver 621.47. Process checks continued through each phase. A previous inference attempt was stopped during warmup when the monitor signalled activity. It supplied no timed windows. Periodic sampling can miss brief loads. The [admission logs](results/idle.json) exclude the local application names.

| Phase | Duration, s | Monitor checks | Start peak, % | Start max, W | Start minimum free, MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| calibrate | 5.4 | 8 | 9 | 44.90 | 10,877 |
| inference | 508.2 | 261 | 12 | 46.28 | 10,790 |
| training | 44.7 | 36 | 8 | 43.97 | 10,966 |
| extended | 61.3 | 44 | 10 | 44.77 | 10,904 |

The [local server](serve25.py) accepts up to 8,192 formatted input IDs and 256 output IDs. Eleven [HTTP checks](results/api.json) cover short chat, arithmetic routing, prompts at four lengths and rejection above the limit. These ran after timing. The offline dashboard never needs a local server.

The comparison covers one RTX 4070 Ti, six long review families and two rounds. It supports no claim about physical X288 silicon, MLPerf, Blackwell or Vera Rubin.

## Recheck without a GPU

Run the following at the repository root with CPython 3.12 or 3.14. Optional runtime tests are described in the [guide](REPRODUCE.md).

~~~sh
python -B -S audit.py --manifest
python -B -S release25/audit250.py
python -B -S -m unittest discover -s release25
~~~

The two historical holdout and peer environments have outstanding GitHub dependency alerts. Their pinned requirements remain for provenance. Neither environment is required for the offline audit.
