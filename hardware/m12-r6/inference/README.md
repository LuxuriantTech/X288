# Qwen3 inference on a host GPU

This experiment runs pretrained language models on one CUDA GPU. Its timings describe
that GPU, the recorded software stack and the Python loop below. They establish no
X288 throughput, training speed, energy use or silicon measurements. The four synthetic
questions are a smoke test with expected answers. They cannot establish general model quality.

## Run one model

From the study root, on Linux with Python 3.10+, use a BF16-capable CUDA build of
PyTorch appropriate for the GPU, Transformers with native Qwen3 support (4.51+),
Hugging Face Hub, tokenizers, safetensors and Jinja2. The recorded versions are in
each result. See the [Qwen3 model card](https://huggingface.co/Qwen/Qwen3-0.6B)
and the [Transformers Qwen3 API](https://huggingface.co/docs/transformers/model_doc/qwen3).

~~~sh
python -B inference/run.py --gpu --model 0.6B
python -B inference/run.py --gpu --model 4B --snapshot /path/to/verified/snapshot
~~~

Each successful invocation replaces only its own file, such as
`inference/qwen3-0.6B.json`. Use a separate working copy to preserve a released run.
The optional snapshot must contain exactly the required versions of all files
selected by `files()`. Extra files are ignored. Without a snapshot, the script requests
public files anonymously from the Hub and retries a failed Hub transfer over HTTPS
unless Hub offline mode is enabled. No credentials or remote model code are needed.
The cache may retain multiple models. Reserve disk space for the weights, adequate
host RAM during loading and additional GPU memory for activations and KV caches.
Use one process per model. The table lists supported models. Only a retained JSON
record documents a completed run.

| Model on Hugging Face | Distinct parameters | Weight download, decimal GB | Pinned revision |
|---|---:|---:|---|
| [0.6B](https://huggingface.co/Qwen/Qwen3-0.6B) | 596,049,920 | 1.50 | c1899de289a04d12100db370d81485cdf75e47ca |
| [1.7B](https://huggingface.co/Qwen/Qwen3-1.7B) | 1,720,574,976 | 4.06 | 70d244cc86ccca08cf5af4e1e306ecf908b1ad5e |
| [4B](https://huggingface.co/Qwen/Qwen3-4B) | 4,022,468,096 | 8.05 | 1cfa9a7208912126459214e8b04321603b3df60c |
| [8B](https://huggingface.co/Qwen/Qwen3-8B) | 8,190,735,360 | 16.38 | b968826d9c46dd6066d109eabc6255188de91218 |
| [14B](https://huggingface.co/Qwen/Qwen3-14B) | 14,768,307,200 | 29.54 | 40c069824f4251a91eefaf281ebe4c544efd3e18 |
| [32B](https://huggingface.co/Qwen/Qwen3-32B) | 32,762,123,264 | 65.52 | 9216db5781bf21249d130ec9da846c4624c16137 |

The runner checks a manifest before loading. Each line contains a filename, a space,
and its Hub object ID. The ID is the file SHA-256 for safetensors and tokenizer.json
and the Git blob ID for the six other possible metadata files. Sort lines in ascending
order and join with LF, without a final LF. SHA-256 of those bytes must match the
digest pinned in `MODELS`. These pins were derived from the public Hub file metadata.
The parameter count uses the live model iterator, counting shared embeddings once.

## What the numbers mean

* Each model uses BF16 weights, PyTorch SDPA, batch size one, evaluation mode and
  greedy decoding with the Qwen non-thinking chat template. Each invocation starts
  with an empty KV cache. No sampling or model-specific prompt adjustments are used.
* `cases()` defines the complete prompts. The answers are 95, the ten sorted
  comma-separated integers, lowercase yes, and 3528 from bin 073 of 160 records.
  The scorer removes only the terminal stop ID (151645 or 151643), decodes the rest
  and strips outer whitespace. Exact equality is case-sensitive. Reaching the
  40-token limit without a stop counts as incorrect. Every prompt has one vote.
* Each prompt gets one unmeasured warm-up of up to four generated tokens and three
  timed repetitions. The runner requires equal token sequences across the repetitions.
  The JSON preserves those IDs, raw text, counts and three pairs of nanosecond values.
* Timings start after CUDA synchronization with the prompt already on the GPU.
  The first value is elapsed host time through the first token ID read. The second
  measures subsequent token generation through the last ID read. Each greedy step
  includes a blocking host read. Downloads, loading, tokenization and rendering text
  are excluded. The summary reports the median first-token time across 12 samples.
  The decode rate divides all post-first token steps, including terminal stop tokens,
  by their total elapsed seconds. It is undefined when every first token is a stop.
* Per-prompt peak bytes use the PyTorch CUDA allocation high-water mark reset after
  warm-up. They include resident weights and live work buffers. They exclude reserved
  but unused allocator space, loading peaks and memory managed outside PyTorch.
  The summary takes the largest per-prompt value.

## Offline checks

~~~sh
python -B -S inference/test_inference.py
python -B -S inference/audit.py
~~~

The tests use only in-memory fixtures. The audit requires at least one result,
validates every JSON in this directory against the supported models, checks token
ranges, stop conditions, memory and timing bounds, and recomputes scores and summary
statistics. It does not retrieve the tokenizer, re-decode tokens, authenticate the
recording, or reproduce a GPU run. A fresh run may differ on another software stack.
