# Fixed-input greedy holdout

The [12 English passages](prompts.json) were written for this test. They
cover narrative, correspondence, an informal experiment, Python, SQL, sensor
data, two reasoning problems, two record lookups, an arithmetic pattern and
a binary image format. They range from free prose to repetitive examples.
None uses the timing prompt or a continuation from an earlier release.

The first 256 checkpoint tokens of each passage were retained. All 12 raw
strings re-encode to their [frozen IDs](inputs.json), including any trailing
whitespace. The text and ID hashes were fixed before generation. No case was
chosen or discarded based on a model response. This is a small, purpose-built
suite. The inputs and results are visible in this release, so future tuning
against them would invalidate their use as unseen evaluation data.

## What the IDs mean

The independent reference runs the native Hugging Face `Qwen3ForCausalLM`
on one CPU thread in FP32, with eager attention and a fresh cache per case.
It uses raw text with no chat template or added special tokens. The final
prefix position predicts the first output. Each subsequent step feeds the
preceding greedy token back to the model. Selection is the first maximum
over all 151,936 logits. There is no sampling or early stop, even at EOS.

[records.json](records.json) contains the `prefix` and 32 generated `greedy`
IDs for each case. The 384 decisions are correlated within sequences.
They provide a reference for greedy trajectory agreement. They do not
establish factual accuracy, answer quality or throughput.

## Reproduce offline

Use the [pinned Qwen3-0.6B checkpoint](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca)
with `model.safetensors`, `config.json`, `tokenizer.json` and its
[Apache 2.0 license](https://huggingface.co/Qwen/Qwen3-0.6B/blob/c1899de289a04d12100db370d81485cdf75e47ca/LICENSE).
[summary.json](summary.json) lists the SHA-256 digests and tested versions.
The [wheel lock](requirements-win-py314.txt) targets Windows x64, CPython
3.14.11, PyTorch 2.16.0+cpu and Transformers 4.57.6.

From the release root in PowerShell, set the three environment variables
below to a checkpoint directory, an isolated dependency directory and a
scratch directory outside the release. A local wheelhouse is needed only
when installing into an empty dependency directory.

```powershell
# Optional offline setup with an existing wheelhouse.
python -B -m pip --isolated install --disable-pip-version-check --no-index --find-links $env:WHEELHOUSE --only-binary=:all: --require-hashes --no-compile --target $env:QWEN_DEPS -r holdout/requirements-win-py314.txt

$env:PYTHONPATH = $env:QWEN_DEPS
python -B -S holdout/build.py --model-dir $env:QWEN_MODEL --output $env:QWEN_SCRATCH
```

The script checks file hashes and tokenization before inference. It writes
the regenerated records and summary to the scratch directory and exits
with a nonzero status if the records differ from the published IDs. Floating
point differences across processors can change a close decision and every
later token. The package excludes weights, dependency wheels and logits.
