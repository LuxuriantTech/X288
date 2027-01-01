# Exploratory training with CUDA graph replay

This follow-up asks whether a captured optimizer step can shorten the time from a fresh model to a measured validation target, and whether it speeds up an entire 640-update run through a verified checkpoint. These are separate measurements from the [main training study](TRAINING.md). The validation schedule and timing boundaries changed, so the two experiments should not be pooled.

## Fixed design

Both arms train the same 7,626,880-parameter byte decoder from a new initialization. They reuse the original 39 training documents, four held-out documents, 24,320 nonoverlapping validation targets, optimizer hyperparameters and batch sampler. Each run processes 1,310,720 training targets in 640 updates with BF16 autocast, FP32 master parameters, causal SDPA and fused AdamW. Both arms run on the same non-default CUDA stream.

| Arm | How the updates execute |
| --- | --- |
| B | Dispatch all 640 updates eagerly, using the optimized path from the main study. |
| C | Enable capturable fused AdamW. Run the first five real updates eagerly, record one complete forward, loss, backward and optimizer step, then replay it for the remaining 635 updates. |

The seed and order pairs are 2401 BC, 2402 CB, 2403 CB and 2404 BC. Within each pair, the initial parameter digest, initial loss and batch digest must agree. Each seed has a distinct initialization.

Recording does not count as an update. All optimizer counters must equal five immediately before and after capture. The graph reads a static input buffer. Each replay receives a fresh copy of the scheduled batch and saves a clone of the scalar loss before its storage is reused. Clearing gradients to None before recording lets backward write fresh gradients at stable addresses. All optimizer counters must equal the expected number of completed updates at each validation check.

Both arms copy each input to an audit buffer before its step. The final buffer digest must match the independently regenerated 640-batch schedule. This checks data staging, including the graph's static input copies. The code records each loss and checks finite nonzero final gradient norms, changed weights and finite AdamW moments for all 53 parameter tensors. Second moments must be nonnegative. It saves final model weights to disk, reloads into a fresh decoder and requires exact equality of parameter digests and FP32 validation loss. The checkpoint omits optimizer state. Moment digests are retained for comparison.

## Timing and interpretation

The shared process loads the source corpus and validation batches, then runs five disposable eager warmup steps and validation. Each timed run begins before seeding, model creation and optimizer construction. It includes batch sampling and transfers, input checks, initial scoring, every update, graph recording where applicable and validation every 80 updates. The fixed evaluator uses explicit attention and FP32 with TF32 matrix multiplication disabled. Scoring never drives model selection, stopping or learning rate changes.

- **Time to target** is elapsed time at the first completed validation check at or below 2.0 nats per byte, including the counter check. The observed points are steps 0, 80, 160, 240, 320, 400, 480, 560 and 640. There is no interpolation between checks. A missed target is null. Each arm's median target time requires four successes. A median paired target speedup requires all four pairs to succeed. Target wins count only pairs where both arms succeeded.
- **Complete time** extends through step 640, final validation, data and parameter checks, moment hashing, checkpoint writing, strict loading and rescoring. Both paths finish even after reaching the target. Times include CPU diagnostics and filesystem work. They exclude shared process setup, optional process-presence sampling, teardown and writing progress JSON. Repeated runs share a warm process and filesystem cache.
- **Board energy** uses NVML cumulative millijoules around the full timed run. It includes GPU idle intervals during CPU work and other GPU activity. CPU and storage energy are outside the meter. Peak memory is the maximum allocated by PyTorch during a run, including resident inputs. It does not measure total reserved or system memory.
- **Paired summaries** use median B/C elapsed-time ratios, median percentage savings of 100 times (1 minus C/B joules), and median C minus B final loss. The complete speedup range is the observed minimum and maximum across four pairs. Arm-level times, joules and losses are medians. A quality pass requires improvement from initialization and a worst paired increase no greater than 0.05 nats per byte. The audit separately counts exact agreement of weights, moments and all 640 losses. Numeric differences can occur even for the same mathematical workload.

The small repeated corpus, selected threshold, validation cadence, single board and four seeds limit interpretation. These timings do not predict large-model training or the performance of proposed hardware. Offline checks reconstruct data schedules, verify the recorded traces and recompute summaries. Independent verification of GPU execution requires a fresh run.

## Reproduce

From the repository root, the evidence checks use the Python standard library.

```console
python -B -S -m unittest -v studies.context24.test_graph24
python -B -S studies/context24/graph_audit.py studies/context24/results/graph.json
```

For collection use the [training environment](TRAINING.md#reproduction) with CUDA graph support. Allow about 250 MB of scratch disk. A new output name preserves the archived run.

```console
python -B studies/context24/graph24.py --out ../graph-repeat.json --scratch ../graph-scratch
python -B -S studies/context24/graph_audit.py ../graph-repeat.json
```

On Windows, optional `--monitor executable.exe` checks process presence immediately before and after each run. The report stores booleans. These samples do not establish continuous activity or isolate GPU load.

## Secondary descriptive milestones

The primary target of 2.0 nats per byte stays fixed, including when a run misses. After the first A/B training pair, before collecting the B/C graph campaign, we also selected 3.0 and 2.5 nats per byte to describe earlier progress. These two thresholds are exploratory. [The study auditor](verify24.py) finds the first scheduled check at or below each level and reports the median paired time ratio only if all four pairs qualify. It makes no interpolation between checks. A missed threshold is never treated as a hit at the last update.
