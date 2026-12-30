# ExLlamaV3 baseline

Batch one on a GeForce RTX 4070 Ti, Windows x64, NVIDIA driver 621.47. All 12 prompts use the original 256 IDs in **holdout/inputs.json**. One warmup request preceded three full passes in file order. Each request generated 32 greedy IDs with no early stopping.

| Measured interval | Median over 36 requests | Pooled output tokens/s |
| --- | ---: | ---: |
| Prefill through first output ID on host | 10.681 ms | |
| Next 31 IDs | 309.794 ms | 98.240 |
| Full 32 IDs | 320.262 ms | 97.933 |

Pooled rates divide the total number of IDs by the sum of the corresponding wall times. Medians are computed independently. See [results.json](results.json) for every timing, output ID, input hash, source model hash and runtime configuration.

Every repeat returned the same IDs. Against the first 32 greedy IDs per prompt in **holdout/records.json**, 11 of 12 continuations matched exactly. The first difference on **daily_counts** occurred at output 14, using one-based indexing. In total 365 of 384 positions matched. One different choice changes the context for later tokens, so position agreement does not measure isolated next-token accuracy.

## Method and scope

The [Qwen3-0.6B checkpoint](https://huggingface.co/Qwen/Qwen3-0.6B) contained 311 BF16 tensors. ExLlamaV3 loaded its [Qwen3 architecture](https://github.com/turboderp-org/exllamav3/blob/v1.7.6/exllamav3/architecture/qwen3.py) with [FP16 linear weights](https://github.com/turboderp-org/exllamav3/blob/v1.7.6/exllamav3/modules/linear.py), FP16 KV cache and default CPU embedding placement. The cache holds 512 tokens. Each request starts at position zero and rewrites the prefix, with no cross-request prefix reuse.

The harness uses the low-level cached [generation API](https://github.com/turboderp-org/exllamav3/blob/v1.7.6/examples/generation_loop.py), forwarding the entire prompt with last-row logits for token one, then one token per step. Argmax runs on logits and each chosen ID returns to the host before the next step. CUDA synchronization brackets the wall clock and first-token boundary. The decode interval includes collecting the output list. Model loading, input tensor preparation, warmup, tokenization and text rendering are excluded. The reserved attention mode name in the API does not identify a specific CUDA kernel.

These numbers describe this Python loop and one local GPU. EXL3 quantization, alternative generator APIs, throughput batching and other hardware were outside this test. Differences in runtime precision and sampling overhead limit cross-engine comparisons. The benchmark reads prompts only. The separate verification script reads the reference completions after inference.

## Reproduce

Use Windows x64, CPython 3.12 (tested with 3.12.13), uv and a CUDA 12.8 compatible NVIDIA driver. The [official ExLlamaV3 1.7.6 release](https://github.com/turboderp-org/exllamav3/releases/tag/v1.7.6) and [PyTorch CUDA wheel index](https://download.pytorch.org/whl/cu128/torch/) provide the two binary wheels pinned by URL and SHA-256 in [requirements.txt](requirements.txt). The other dependencies use versioned PyPI wheels. No model or third-party binary is bundled.

From this directory, set the QWEN3_MODEL environment variable to the original directory containing config.json, model.safetensors and tokenizer.json. Run in PowerShell with a separate environment.

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe --only-binary=:all: --default-index https://pypi.org/simple -r requirements.txt
uv pip check --python .venv/Scripts/python.exe
.venv/Scripts/python.exe benchmark.py --model "$env:QWEN3_MODEL" --out exllama-rerun.json
.venv/Scripts/python.exe verify.py exllama-rerun.json
```

To audit the archived data alone, run **python verify.py** from this directory. This step uses only the Python standard library and does not access the GPU.
