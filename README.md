# Ardoise X288 · v2.0.0

**An experimental CUDA decoder for Qwen3, with measured results from 0.6B through 8B.**

[Engineering report](docs/X288-v2.0.0-EN.pdf) · [Interactive demo download](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v2.0.0-Demo.html) · [Reproduce the measurements](REPRODUCE.md) · [Local API](docs/API.md) · [Hardware studies](hardware/README.md)

X288 checks several possible next tokens in one pass over the weights. A repeated phrase in the visible history supplies a candidate sequence. The model accepts it only up to the first wrong guess, emits its own prediction there and discards later guesses. The software runs on an NVIDIA GPU. The separate circuit and board studies have no role in the performance numbers.

## What changed in v2.0.0

The engine now supports four Qwen3 shapes, sharded checkpoints, independent input and output weights, two new width controllers and generation that stops at the first chat end marker. The release includes 240 chat requests, two sets of 80 numerical follow-ups, 16 retrieval questions per model and independent runs of llama.cpp and ExLlamaV3. Everything was measured on **one GeForce RTX 4070 Ti**. No vendor endorsed these results.

### The original controller still wins on the chat mix

| W12 policy on Qwen3-0.6B | Decode tokens/s | Median request | 95th percentile | Whole outputs matching scalar |
|---|---:|---:|---:|---:|
| One token at a time | 390.8 | 121.7 ms | 140.0 ms | 240/240 |
| **v1 width rule, default** | **490.6** | **98.4 ms** | **121.7 ms** | **240/240** |
| Adaptive width | 482.0 | 101.4 ms | 122.0 ms | 240/240 |

The default improves pooled decode throughput by **25.5%** over the scalar path. The adaptive controller is available for experiments. It lost to the default by 1.7% across this workload. Each method produced the same 10,924 output IDs. Only 22 requests reached an end marker before or at the 48-token cap. The timings exclude tokenization and HTTP.

**Where the savings come from.** On the original 12 passages, *Number words*, *Paper folding* and *Lease queue* supplied 55.22% of saved decode time. On 240 new requests the top quarter supplied 51.29% of v1 savings. Removing those 60 cases leaves a 1.156× speedup. [Inspect the paired times](results/summary.json).

### Scaling helps retrieval

| Qwen3 | Weights | v1 decode tokens/s on 12 fixed passages | Exact crate labels | Letter choices restricted to A–H |
|---|---|---:|---:|---:|
| 0.6B | W12 | 493.1 | 1/16 | 4/16 |
| 1.7B | W12 | 180.3 | 13/16 | 15/16 |
| 4B | W12 | 78.1 | 15/16 | 15/16 |
| 8B | W4 | 98.7 | 16/16 | 16/16 |

The speed and retrieval columns use separate tasks. The 8B run changes model size and precision together. It has one timing trial per passage and method. The remaining profiles have two or three. A perfect result on 16 questions is a narrow observation.

**Fidelity and answer quality are separate checks.** The 0.6B model gave zero exact integer-only responses on the 140 scored chat prompts within 48 tokens, often starting an explanation. The other 100 prompts have no correctness score. On 80 new variants, a system instruction with three examples raised 4B exact answers from 0 to 36 within 16 tokens. [See the protocol](docs/METHODS.md) for the failed constraints and the limits of these tests.

### Same GPU, different runtimes

| 0.6B / 256 input IDs / 32 generated IDs | Request tokens/s | Whole CPU reference matches |
|---|---:|---:|
| X288 W12 with v1 verification | 444.8 | 12/12 |
| llama.cpp b13368, Q8_0 | 263.1 | 7/12 |
| ExLlamaV3 1.7.6, FP16 | 99.4 | 11/12 |

These are measured configurations with different precisions and timing boundaries. The llama.cpp result includes local HTTP. Its internal timers yield 368.7 tokens/s. ExLlamaV3 uses a Python generation loop. All three include processing the prompt. No claim follows about which engine is fastest in general. [llama.cpp samples](peers/llama.json) · [ExLlamaV3 samples](peers/exllama/results.json)

## Run the checks

From the repository root, CPython 3.12 or newer can check the recorded evidence without a GPU, network or third-party packages.

~~~sh
python -B -S audit.py --manifest
python -B -S -m unittest -v test_serve test_evidence test_probes
python -B -S peers/exllama/verify.py
~~~

Open [dashboard.html](dashboard.html) locally to compare measured results offline. After setting up the [isolated GPU environment](REPRODUCE.md), run the local demo with the 0.6B model.

~~~powershell
$env:X288_SIZE = '0.6B'
& $py serve.py --model-dir "$weights\0.6B" --port 8288
~~~

Open the address printed by the server. It binds to 127.0.0.1 and implements a [greedy, non-streaming subset of the OpenAI chat format](docs/API.md). It serves one local W12 model at a time. Stop it with Ctrl+C. The source archive includes no weights or proprietary runtime binaries.

## Repository map

| Area | Start here |
|---|---|
| GPU engine | [Shape profiles](shape.py), [weight loader](model/profiles.py), [execution](engine.py), [CUDA kernels](reuse.cu) |
| Policy and experiments | [Controllers](adaptive.py), [chat stop rule](live.py), [workloads](workloads.py), [recorded evidence](results/summary.json) |
| Hardware | [SystemVerilog and KiCad index](hardware/README.md), [simulation inputs](rtl/), [P06 engineering reference](hardware/p06/X288-Engineering-Reference-EN.pdf) |
| Earlier work | [Complete v1.0.0 archive, including retired files](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v1.0.0-Archive.zip), [original release](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0) |
| Contributing | [Evidence requirements](CONTRIBUTING.md), [release notes](CHANGELOG.md) |

> **Hardware warning.** The v1 logic was simulated separately. The P06 board remains unqualified. Do not fabricate, connect or energize it. There is no physical X288 processor, comparable Blackwell or Vera Rubin system test, MLPerf 405B result, measured rack budget or validated procurement saving.

The original software and SystemVerilog RTL use [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for scope and exclusions. See the [method notes](docs/METHODS.md) for model and algorithm attribution.
