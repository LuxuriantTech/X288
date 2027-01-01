# Full-training comparison for v2.5.0

This study measures the cost of training a small byte decoder from a fresh initialization through a verified checkpoint. It compares paths D and E on the same board. The training kernels, update count and validation documents stay fixed. E changes how validation, audit transfers and checkpoint loading are implemented. The experiment measures their combined effect, so it cannot attribute a time change to any single component or to the optimizer alone.

## Two paths

**D** calls [the v2.4 runner](../release24/training24.py) with its original grouped training graph. Validation uses explicit causal attention in FP32, a maximum of eight windows per batch and a final partial batch. Audit copies and checks process each parameter and its moments individually. Reload constructs a new decoder and replaces its initialized weights from disk.

**E** reuses the same model, eager update, grouped update, sampler and optimizer settings. It changes three parts of the measured run.

1. After initialization, the scorer processes all 95 validation windows in one FP32 batch with native causal scaled dot-product attention. It calls the base decoder's forward method directly to keep the residual path in FP32. Every window has independent causal attention. This can increase peak allocation. The initial evaluation always uses D's scorer. At the final step and whenever a batched score falls within 0.0001 nats per byte of 2.0 or 2.5, E also runs D's explicit scorer and uses the explicit result. The two values must differ by at most 0.0001 at each such check. Other intermediate points use only the batched calculation. The observed maximum difference covers directly compared points only.
2. Model snapshots and AdamW moments use contiguous transfers with shaped views in the original tensor order. The CPU checks finite weights, changes to each tensor, finite nonzero moments and nonnegative second moments. Hashes include tensor names and original FP32 bytes in the same order as D. The optimizer counters and gradient checks cover all model tensors.
3. E saves real weights with PyTorch, reads them back through a memory-mapped file, and assigns the loaded tensors to a new decoder constructed on the meta device. This avoids generating random weights that would immediately be overwritten. Strict loading requires all model parameters. E rebuilds the nonpersistent triangular mask and hashes the file and reloaded model. Both paths rescore the reloaded decoder using the original explicit FP32 evaluator. Each run requires exact agreement of the final and reloaded parameter digests and validation losses. Checkpoints contain model weights only.

## Matched trials

The [v2.4 protocol](../release24/TRAINING.md) and [original data specification](../studies/context24/TRAINING.md) describe the decoder and sampler. Each run updates all 7,626,880 parameters across 53 tensors. The model has six blocks, 320 channels, five attention heads and separate byte input and output matrices. The training set contains 209,273 bytes from 39 project files. Four separate files supply 24,320 nonoverlapping held-out targets. The audit pins document digests and rejects exact validation windows present in training. Vocabulary and shorter fragments can recur. These narrow data cannot establish broader language quality.

| Seed | 2401 | 2402 | 2403 | 2404 |
| --- | --- | --- | --- | --- |
| Run order | DE | ED | ED | DE |

Each pair must start with identical weight digests, initial FP32 loss and deterministic sample sequences. A GPU copy of the input seen at each update must reproduce the scheduled byte digest. Both arms use BF16 autocast, BF16 training residuals and LayerNorm views, FP32 master parameters and AdamW moments, and capturable fused AdamW with learning rate 0.0004 and weight decay 0.01. Every update uses eight sequences of 256 next-byte targets. The first five updates run eagerly. Graph capture must leave every optimizer counter at five. Each replay performs five sequential updates with separate losses. Counters are checked every 80 updates.

| Budget | Replays after five eager updates | Training targets | Validation checks including initialization |
| ---: | ---: | ---: | ---: |
| 640 updates | 127 | 1,310,720 | 9 |
| 1,280 updates | 255 | 2,621,440 | 17 |

The extended campaign starts from scratch. It preserves the same 640-update input prefix and appends 640 batches sampled with the seed increased by 10,000. The two budgets are summarized separately. Improvement after step 640 is the median within-run loss at 640 minus final loss. Negative values indicate deterioration.

## Timing, energy and quality

Each timer starts before seeding and initialization. It includes transfers, graph recording, every training update, input and state audits, validation and the checkpoint write, read and exact reload checks. The timed checkpoint segment starts immediately before saving and ends after the restored model has been scored and CUDA synchronized. Shared warmup, process checks, boundary callbacks and progress files are outside each timed interval. The paired arms share a warm process. Board joules use cumulative NVML millijoules around the same complete interval. They include board idle time and any other GPU activity during the run, and exclude CPU and storage energy. Peak MiB is the largest PyTorch allocation high-water mark per arm across the four runs.

Every recorded training loss must be finite and positive, and each graph slot must show variation. Each parameter tensor must change and have a finite nonzero final gradient norm. The final explicit score must improve on initialization. A worst paired E minus D increase above 0.05 nats per byte fails the quality tolerance and remains visible. This engineering threshold is separate from the 0.0001 scorer cross-check. The summary counts exact paired agreement of final weights, moment digests and training loss trajectories separately.

For each target the reported time ends at the first qualifying validation check, including the counter check. There is no interpolation. Misses remain null. Per-arm median target times require four hits. The median paired time ratio requires four matched hits. Wins count only matched pairs.

The verifier reports medians per arm, the median paired ratio of D elapsed time to E elapsed time and the median paired board saving of 100 times (1 minus E joules divided by D joules). Ranges give observed extrema over the four pairs. The per-seed records include actual order, times, joules, losses, observed target steps, time ratios and scorer discrepancies. Offline checks reconstruct the schedules and reported summaries. They cannot establish GPU execution independently of the recorded evidence.

## Reproduction

Run from the repository root. The audit and evidence tests use only the Python standard library.

```console
python -B -S -m unittest -v release25.test_training25
python -B -S release25/train_verify25.py release25/results/training.json
python -B -S release25/train_verify25.py release25/results/extended.json
```

For collection use one BF16-capable NVIDIA device with CUDA graph support and the NVML cumulative board energy counter, Python 3.12, PyTorch 2.10.0+cu128 and NumPy. Allow about 250 MB of scratch disk per campaign for the eight checkpoints. Replace PROGRAM.exe with the Windows executable to monitor. Use new output folders.

```console
python -B release25/run25.py training --folder ../train25-640 --scratch ../scratch --monitor PROGRAM.exe
python -B release25/run25.py extended --folder ../train25-1280 --scratch ../scratch --monitor PROGRAM.exe
```

The wrapper applies GPU admission checks. For direct experiments, `release25/training25.py` accepts `--out`, `--scratch`, optional `--monitor` and `--steps 640` or `--steps 1280`. The callable `main(boundary=callback)` invokes `callback(seed, arm, phase)` with phase `before` or `after`. The scratch folder contains progress after each complete arm. The final report is written only after verification.

Set `X288_TRAIN_CPU_TEST=1` and run `python -B -m unittest -v release25.test_training25` for the optional PyTorch check. A short CPU BF16 update tests coverage against the previous implementation, compares the scorers, replays a real checkpoint and rejects missing weights. The test disables oneDNN for CPU backward compatibility. CUDA timing and replay require the GPU campaign.
