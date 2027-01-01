# Paired full training with grouped CUDA graph replay

The release tests whether the time and board energy of a complete training run change when five optimizer updates share a graph replay and the training residual stream uses BF16. The comparison uses a small byte decoder and a fixed validation schedule. The [inference experiment](PREFILL.md) runs a separate Qwen3 model. Measurements here concern the software running on the tested GPU.

## What changes

| Path | CUDA graph | Training residual and normalization |
| --- | --- | --- |
| C | One update per replay, following [the earlier study](../studies/context24/GRAPH.md) | Original decoder with BF16 autocast and FP32 residual additions |
| D | Five sequential updates per replay | BF16 residual activations, LayerNorm inputs and temporary affine views |

C at 640 updates calls the original [graph24.run](../studies/context24/graph24.py) directly. The longer C path extends that protocol using the same single-update graph. D casts the sum of input and position embeddings to BF16, retains BF16 through the residual additions and supplies BF16 scale and bias views to LayerNorm during training. Every master parameter, gradient stored on a master parameter and AdamW moment stays FP32. Both use causal SDPA, BF16 autocast and fused capturable AdamW. Internal accumulation depends on PyTorch and the selected CUDA kernels. Different rounding can change the learned weights. The paired experiment measures the combined modifications and cannot isolate their individual effects.

Each of D's five updates contains its own forward pass, mean next-byte cross-entropy, backward pass and optimizer step. Each uses the preceding update's weights and its own autocast scope. This preserves the update budget and batch size. A single block copy stages five batches, a second copy records them for the input audit, and the graph writes five separate losses. A clone retains these values before the next replay.

## Locked data and budget

The [model and corpus specification](../studies/context24/TRAINING.md) and [input sampler](../studies/context24/train_audit.py) are shared with the earlier experiment. The decoder has six pre-normalized blocks, width 320, five heads, 1,280-wide GELU feed-forward layers, learned positions and separate input and output byte matrices. All 7,626,880 parameters in 53 tensors train from random initialization. The learning rate is 0.0004 with weight decay 0.01, AdamW betas (0.9, 0.999) and epsilon 1e-8. There is no dropout, gradient accumulation or early stopping.

The training set contains 209,273 bytes in 39 project documents and code files. Each sampled window stays in its source file. Validation uses 24,320 nonoverlapping target bytes from four held-out files. The audit pins all original file digests, excludes full validation windows found in training, and verifies the device input sequence against the deterministic sampler. Short fragments and vocabulary can recur. Repeated sampling on this small technical corpus limits the conclusions about general language quality.

| Seed | 2401 | 2402 | 2403 | 2404 |
| --- | --- | --- | --- | --- |
| Run order | CD | DC | DC | CD |

Each pair starts from matching parameter digests and FP32 validation loss. A step processes eight sequences of 256 targets each. Five initial eager updates count toward each budget. Capture must leave all optimizer counters at five. Each campaign uses a fresh initialization per run.

| Updates | Targets per run | C replays | D replays | Validation checks including step zero |
| ---: | ---: | ---: | ---: | ---: |
| 640 | 1,310,720 | 635 | 127 | 9 |
| 1,280 | 2,621,440 | 1,275 | 255 | 17 |

The optional 1,280-update campaign preserves the original 640-update input prefix. The following 640 batches use an independent sampler initialized with the same seed plus 10,000. The longer experiment checks further learning and possible overfitting. Its results are analyzed separately. For each path, the code reports the median of the four within-run loss reductions from step 640 to step 1,280. A negative value indicates deterioration.

## Measurement and audit

A shared non-default stream and process serve both arms. Shared startup includes the original disposable eager warmup, validation and loading of validation inputs. The measured interval starts before seeding and initialization. It includes batch construction, transfers, input checks, graph capture, all updates, validation, final parameter and optimizer checks, model saving, a strict reload into the original FP32 decoder and validation of the restored model. Timing ends after confirming the reloaded parameter digest and loss. Optional process checks, boundary callbacks, progress files, setup and teardown are outside each timed interval.

The meter brackets the same interval using cumulative NVML millijoules. Board joules include idle intervals during diagnostics or disk work and any concurrent GPU activity. The meter excludes host CPU and storage energy. Peak MiB is the largest PyTorch allocation high-water mark across runs of that arm. Allocator reserves and other programs are outside this metric.

The common evaluator uses explicit causal attention and FP32 with TF32 matrix multiplication disabled. Scoring takes place at step zero and every 80 updates. For each threshold, 2.5 and 2.0 nats per byte, the first observed hit includes validation and the counter check. A missed threshold is null. There is no interpolation. Each arm's median target time requires four hits. Paired target speedup requires all four pairs to reach the threshold. Target wins count only matched pairs.

Every run must have finite recorded losses and nonconstant traces for each graph slot. Every parameter tensor must change, have a finite nonzero final gradient norm and have finite AdamW moments. Step counters must match at each validation. The scorer must reproduce final loss exactly after reload. The model checkpoint stores weights only. Final weight, optimizer moment and loss-trace agreement across arms are counted separately.

Summaries give per-arm medians, the median paired ratio of C time to D time, and median paired savings computed as 100 times (1 minus D joules divided by C joules). Ranges are observed extrema over four pairs. Loss change is D minus C in nats per byte. Each final score must improve on initialization. A worst paired increase above 0.05 fails the chosen quality tolerance and remains visible. This engineering gate cannot establish statistical equivalence. The standard-library audit verifies the recorded data and recomputes summaries. It cannot independently establish GPU execution from a JSON file.

## Reproduction

Run from the repository root. Supply the actual JSON path to the standalone verifier.

```console
python -B -S -m unittest -v release24.test_training24
python -B -S release24/training_verify.py path/to/training.json
```

For collection use one BF16-capable NVIDIA device with CUDA graph support and the NVML cumulative energy counter. The runner uses PyTorch 2.10.0+cu128 and NumPy. Keep about 250 MB of scratch disk per campaign for the eight FP32 model checkpoints. Use a fresh output location for each run. The release wrapper applies the [idle admission checks](idle24.py) and requires a Windows executable name for process monitoring.

```console
python -B release24/run24.py training --folder ../train-640 --scratch ../scratch --monitor PROGRAM.exe
python -B release24/run24.py extended --folder ../train-1280 --scratch ../scratch --monitor PROGRAM.exe
python -B -S release24/training_verify.py ../train-640/training.json
python -B -S release24/training_verify.py ../train-1280/extended.json
```

For direct experiments, `release24/training24.py` accepts `--out`, `--scratch`, optional `--monitor` and `--steps 640` or `--steps 1280`. The direct runner omits the wrapper's idle admission. Calling `main(boundary=callback)` invokes `callback(seed, arm, phase)` with phase `before` or `after` outside the timed interval. A CUDA error stops the collection with the seed and arm. The scratch directory retains progress for completed arms. The final JSON is written after the full audit passes.

For an optional single-thread CPU test, set `X288_TRAIN_CPU_TEST=1` and run `python -B -m unittest -v release24.test_training24` in the PyTorch environment. The test checks five actual BF16 updates on short sequences, precision of master weights, parameter and moment coverage and reload into the original decoder. It disables oneDNN for CPU BF16 backward compatibility. CUDA graph behavior requires the GPU run.
