# Offline FP32 reference

The reference uses the native Hugging Face `Qwen3ForCausalLM` on CPU, eager
attention, one compute thread and model evaluation mode. The local BF16
checkpoint is loaded into FP32. The reference does not import the candidate
inference implementation or use its KV cache.

[Twelve original sequences](prompts.json) cover prose, arithmetic, Python
and structured lookup. Prefix lengths range from 128 to 1,192 tokens.
Each sequence is encoded once as raw text without a chat template or added
special tokens. The final 16 IDs are the fixed targets. Row 0 scores target
0 from the final prefix position. Row `i` scores target `i` after feeding
targets `0` through `i-1`. Each case starts with a fresh cache. There are
192 prediction rows and 29,171,712 logits. These hand-authored continuations
test numerical agreement on fixed inputs. They do not measure general task
accuracy or free-running generation.

## Rebuild

Use CPython 3.14.11 on Windows x64 with local copies of the [Qwen checkpoint](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca)
files `model.safetensors`, `config.json`, `tokenizer.json` and `LICENSE`
([Apache 2.0](https://huggingface.co/Qwen/Qwen3-0.6B/blob/c1899de289a04d12100db370d81485cdf75e47ca/LICENSE)).
The script verifies all four SHA-256 hashes before loading the model.
The [lock file](requirements-win-py314.txt) pins the tested CPU-only wheels,
including PyTorch 2.16.0+cpu, Transformers 4.57.6, tokenizers 0.22.2 and
NumPy 2.5.1. No model files or dependency wheels are bundled.

From the release root in PowerShell, point the paths below to private local
directories. Use an existing isolated dependency folder or install into an
empty one from a local wheelhouse. The following commands need no network.

```powershell
$parent = Split-Path $PWD -Parent
$deps = Join-Path $parent "qwen-deps"
$model = Join-Path $parent "qwen3-0.6b"
$out = Join-Path $parent "qwen-reference"
# Skip this installation line if the pinned dependencies are already present.
python -B -m pip --isolated install --disable-pip-version-check --no-index --find-links (Join-Path $parent "wheelhouse") --only-binary=:all: --require-hashes --no-compile --target $deps -r oracle/requirements-win-py314.txt
$env:PYTHONPATH = $deps
python -B -S oracle/build.py --model-dir $model --output $out
python -B -S oracle/verify.py --output $out
python -B -S oracle/check_lookup.py --model-dir $model --out "$out/lookup_cpu.json"
```

## Contract and verification

The private `ref.json` maps each case to `prefix` and `targets`. Each private
`<case>.npy` stores a C-contiguous little-endian FP32 array of shape
`[16, 151936]`. [records.json](records.json) adds reference `top1` IDs and
`logits_sha256` for the whole NPY file, including its header. [summary.json](summary.json)
records versions, asset hashes, lengths and input hashes. Keep raw logits
outside the release directory.

The verifier checks shapes, finite values, record consistency, exact file
hashes and all top-1 IDs. It reports exact NPY and top-1 matches separately.
Different CPU math libraries or instruction sets may change low-order bits
and therefore file hashes even when all top-1 IDs agree.

The separate lookup check reconstructs the exact chat tokens from the 16
questions in [the GPU lookup file](../results/lookup.json). It runs eight
greedy steps in Transformers, then removes the stop marker and following
tokens, strips surrounding whitespace and compares the entire remaining
answer with the requested letter. Compare with [the saved CPU run](../results/lookup_cpu.json).
The file hash anchors the original fixture and its GPU outputs. It does
not affect CPU predictions.

