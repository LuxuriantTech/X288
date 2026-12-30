# Ardoise X288 · v2.1.0

**An experimental CUDA inference engine for Qwen3.** X288 verifies several possible next tokens in one pass over the weights. This release adds a new width controller, graph reuse across prompt lengths and an optional calculator for integer word problems.

[Engineering report](docs/X288-v2.1.0-EN.pdf) · [Download the interactive demo](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.1.0-Demo.html) · [Reproduce the measurements](REPRODUCE.md) · [Local API](docs/API.md) · [Hardware studies](hardware/README.md)

## Where performance improved

On one **GeForce RTX 4070 Ti**, mean time inside the Qwen3-0.6B backend fell from **183.89 to 155.72 ms per request** across three runs of a 128-question stream. That is a **15.3% reduction** on this workload. Keeping eight recent prompt lengths increased program reuse from 26 to 78 hits per stream. The model still reads each new prompt. This timing includes tokenization and cache misses and excludes HTTP and model loading.

| Serving configuration | Run 1 | Run 2 | Run 3 | Mean per call |
| --- | ---: | ---: | ---: | ---: |
| Previous v1 rule, two prompt lengths | 19.66 s | 24.12 s | 26.84 s | 183.89 ms |
| New controller and shared graphs, two lengths | 19.38 s | 23.37 s | 27.70 s | 183.45 ms |
| **New controller and shared graphs, eight lengths** | **17.41 s** | **18.57 s** | **23.82 s** | **155.72 ms** |

Time varied substantially between runs. Configurations rotated within each round. The extra cache capacity accounted for most of the measured gain. Traffic with different length patterns may behave differently.

### Warm decode is effectively tied with the old default

| Qwen3-0.6B W12, one request at a time | Decode IDs/s | Median wall time | p95 wall time | Dispatches |
| --- | ---: | ---: | ---: | ---: |
| Scalar | 382.34 | 125.74 ms | 135.74 ms | 5,816 |
| v1, default in v2.0 | 454.53 | 106.80 ms | 125.49 ms | 4,758 |
| LiveWidth, adaptive in v2.0 | 444.72 | 108.40 ms | 123.44 ms | 4,931 |
| New width rule with the original transfers | 453.39 | 106.06 ms | 126.42 ms | 4,755 |
| **v2.1 controller and pinned status copy** | **455.45** | **106.65 ms** | **126.16 ms** | **4,755** |

All four timed variants matched the scalar output on every request in each of three passes. Decode rate excludes the first ID. Scalar ran once per request. Against LiveWidth, the new rule alone gained **1.95%** and the complete v2.1 path gained **2.41%**. Against v1 the full path gained **0.20%**, with a paired 95% interval from **−0.11% to +0.49%**. This does not establish a warm decode improvement over v1. Conversation was slightly slower at 420.01 versus 421.67 IDs/s.

**GPU energy increased.** Short windows yielded 0.4681 versus 0.3991 J per output ID for v2.1 and v1. The longer follow-up yielded 0.4442 versus 0.4269 J, about **4.1% higher**. The second test also changed arena size. Neither test measures the entire computer. [Read the protocol](docs/PERFORMANCE.md) and [inspect the audited numbers](results/summary-2.1.json).

## Arithmetic with a calculator

Set `x288_math` to `true` for one integer-valued problem. Qwen3 proposes an expression. A bounded parser evaluates it using exact fractions, with no execution of model-generated code. Ordinary chat remains the default. The expression can be wrong even when it parses or happens to yield the right number.

| Model | Plain | v2.0 examples | Assisted | Rejected within assisted |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-0.6B | 0/64 | 4/64 | **22/64** | 27 |
| Qwen3-1.7B | 0/64 | 15/64 | **29/64** | 14 |
| Qwen3-4B | 0/64 | 29/64 | **41/64** | 17 |

A strict match requires the whole trimmed reply to equal the answer. Of 192 plain replies, 186 reached the 48-ID limit without ending. This is a narrow test of answer accuracy and formatting. The assisted route changes the prompt and adds computation. On 4B it gained 20 correct answers and lost eight versus the earlier examples. Generation took 11.27 s versus 7.11 s across the 64 problems, excluding parsing and tokenization. [Scoring rules](docs/MATH.md) · [Frozen cases](docs/EVALUATION.md) · [Raw 4B replies](results/math-4B.json).

## How verification works

An earlier matching suffix in the visible history supplies a candidate sequence. The model accepts it up to the first wrong guess, emits its own correction and discards later guesses. The [controller](docs/CONTROLLER.md) selects the next width using past results. A single-stream [decode bank](wide.py) shares compatible CUDA graphs across prefix lengths. A 32-byte status copy inside each graph lets the host observe completed work after one stream wait.

### Earlier experiments

The [v2.0 report](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v2.0.0-EN.pdf) covers models through Qwen3-8B W4, 240 chat requests, retrieval and independent llama.cpp and ExLlamaV3 measurements. Those results remain [auditable](results/summary.json). The new performance study covers 0.6B W12 only. Different workloads prevent direct comparisons of headline rates across releases.


## Run the checks

From the repository root, CPython 3.12 or newer can check the recorded evidence without a GPU, network or third-party packages.

~~~sh
python -B -S audit.py --manifest
python -B -S -m unittest -v test_serve test_evidence test_probes test_challenges test_controller test_math_mode test_math_audit test_bank test_release21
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
| Policy and experiments | [Controller](controller.py), [chat stop rule](live.py), [questions](challenges.py), [auditor](audit21.py) |
| Hardware | [SystemVerilog and KiCad index](hardware/README.md), [simulation inputs](rtl/), [P06 engineering reference](hardware/p06/X288-Engineering-Reference-EN.pdf) |
| Earlier work | [v2.0.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.0.0-Archive.zip), [Complete v1.0.0 archive, including retired files](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v1.0.0-Archive.zip), [original release](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0) |
| Contributing | [Evidence requirements](CONTRIBUTING.md), [release notes](CHANGELOG.md) |

> **Hardware warning.** The v1 logic was simulated separately. The P06 board remains unqualified. Do not fabricate, connect or energize it. There is no physical X288 processor, comparable Blackwell or Vera Rubin system test, MLPerf 405B result, measured rack budget or validated procurement saving.

The original software and SystemVerilog RTL use [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for scope and exclusions. See the [method notes](docs/METHODS.md) for model and algorithm attribution.
