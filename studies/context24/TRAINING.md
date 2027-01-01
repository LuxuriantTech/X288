# Training a byte decoder from random weights

This pilot asks how quickly a single GPU can train all 7,626,880 parameters of a small causal decoder at a fixed update budget. It also checks the effect on validation loss. The separate Qwen3 inference experiment has different data, software and objectives. The training code uses PyTorch on an existing NVIDIA GPU. It does not exercise proposed X288 hardware.

## Model and paired comparison

Six pre-LayerNorm residual blocks operate on 320 channels. Each block contains five causal attention heads of width 64 and a 1,280-channel GELU feed-forward layer. The model learns absolute positions, uses separate byte embedding and output matrices, and has a final LayerNorm. Linear projections have no bias. All 53 parameter tensors are trainable. Matrices start at independent normal samples with standard deviation 0.02. LayerNorm starts at unit scale and zero offset.

| Arm | Causal attention | AdamW implementation |
| --- | --- | --- |
| A | Explicit scaled scores, triangular mask, softmax, value product | PyTorch foreach |
| B | PyTorch scaled_dot_product_attention with is_causal=True | PyTorch fused |

Both paths use CUDA BF16 autocast with FP32 master parameters and FP32 cross-entropy. PyTorch selects the available SDPA backend. Internal accumulation and reduction order can differ. This comparison combines two implementation choices and cannot identify either contribution separately. No specific FlashAttention kernel is assumed.

Each run takes 640 AdamW steps at a constant learning rate of 0.0004, weight decay 0.01 on all parameters, betas (0.9, 0.999) and epsilon 1e-8. Each step computes mean next-byte cross-entropy for eight sequences of 256 targets and performs one backward pass and optimizer update. There is no dropout, gradient accumulation, early stopping or checkpoint selection. Each run processes 1,310,720 targets.

## Inputs and holdout

The fixed [file lists](train_audit.py) select 39 pre-existing English technical documents and implementation files from X288 v2.3, totaling 209,273 training bytes. Sampling uses original file bytes, including whitespace. No external data, inference prompt banks, generated answers or runtime logs are loaded. The four validation files are [projection notes](../../docs/PROJECT23.md), [hardware notes](../../hardware/README.md), [server code](../../serve.py) and [controller code](../../adaptive.py). A manifest records byte counts and SHA-256 digests. Preserve original line endings.

For each seed the sampler chooses a training document with probability proportional to the number of possible 257-byte windows and then a uniform start within that document, with replacement. A window supplies 256 shifted input and target pairs. The device batch digest includes the full 257 bytes of each sequence in consumption order. Validation advances by 256 positions within each file, discards incomplete tails and excludes exact duplicate windows and any complete window present in a training file. Its 24,320 targets do not overlap each other. Short fragments and vocabulary may recur across files. The model sees training bytes repeatedly. This narrow holdout cannot establish general language quality.

| Seed | 2401 | 2402 | 2403 | 2404 |
| --- | --- | --- | --- | --- |
| Order | AB | BA | BA | AB |

Model initialization and sampling restart at the pair seed. The audit checks distinct initial states across seeds and identical initial states, batches, initial validation loss and update budgets within each pair. The scorer always uses explicit causal attention in FP32 with TF32 matrix multiplication disabled. It sums validation negative log-likelihood and divides by the exact target count, including the final short batch. Natural logarithms give nats per byte.

## Measurement boundaries

- **Training rate and energy** cover the update loop from resident GPU batches through final CUDA synchronization. The interval includes clearing gradients, forward and loss computation, backward propagation, optimizer state creation, parameter updates, and retaining detached losses on device. Counter reads bracket the wall timer. The [meter](../../meter.py) takes the difference of cumulative NVML millijoule readings from one physical board. Board energy includes other GPU activity and idle draw. It excludes CPU and system power. No idle subtraction is applied. Peak allocated memory measures live PyTorch allocations during this interval, including resident inputs. It excludes allocator reserves and other processes.
- **Validation time** sums initial and final scoring. **Checkpoint time** includes writing the final FP32 model, hashing the file, strict loading into a fresh decoder, hashing restored parameters and rescoring validation. Only model weights are saved. The checkpoint supports evaluation. Resuming the optimizer would require additional state.
- **Complete run time** starts before seeding and initialization and ends after the reload checks and result assembly. It includes batch construction, transfers, diagnostics and the two intervals above. **Setup time** runs from the script's initial timer before importing PyTorch through shared corpus preparation and five disposable warmup steps per path. **Campaign time** includes setup, eight complete runs and writing progress files. It excludes interpreter startup, final offline audit and publication of JSON. Runs share a warm process. Neither a per-arm process cold start nor full-campaign energy is measured.

The audit checks all 640 recorded losses, finite nonzero final gradient norms for every parameter tensor, a change in each tensor from initialization, finite final weights checked at collection, and the minimum and maximum AdamW step counters. A change to a tensor need not affect every scalar, especially unused embedding rows. Reloaded parameter bytes and validation loss must match exactly. The public JSON records the checks and digests. Offline replay verifies consistency and reconstructs input schedules. Independent verification of weight contents requires the local checkpoints or a new training run.

## Reading the results

The auditor reports medians of four per-arm rates and losses. Speedup is the median paired B/A training rate. Board saving is the median paired 100 times (1 minus B/A energy per 1,000 targets). Loss change is the median paired B minus A validation loss. The quality check requires every run to improve on initialization and the worst B minus A increase to stay at or below 0.05 nats per byte. A failing paired tolerance remains visible in the summary. It is an engineering threshold, with no statistical equivalence claim. Ranges show observed extrema across four pairs. There is no extrapolation to larger models, multi-GPU runs or silicon efficiency.

## Reproduction

Run from the repository root. The offline checks use only the Python standard library.

```console
python -B -S -m unittest -v studies.context24.test_train24
python -B -S studies/context24/train_audit.py studies/context24/results/train.json
```

For collection use one BF16-capable NVIDIA device with NVML total-energy support, PyTorch 2.10.0+cu128 and NumPy. Reserve about 250 MB of scratch disk for the eight model checkpoints. Use a new output name to preserve published measurements.

```console
python -B studies/context24/train24.py --out ../training-repeat.json --scratch ../training-scratch
python -B -S studies/context24/train_audit.py ../training-repeat.json
```

Set the environment variable `X288_TRAIN_CPU_TEST=1` and run `python -B -m unittest -v studies.context24.test_train24` in the PyTorch environment for an optional single-thread CPU test of both update paths, causal masking and exact model reload.
