# Ardoise X288 · v2.2.0

**Verified decoding for Qwen3 on NVIDIA GPUs.** X288 checks several possible next tokens in one pass over the weights. This release adds a fallback when a prompt contains no earlier match, aligned W12 weight reads and a revised optional arithmetic mode.

[Engineering report](docs/X288-v2.2.0-EN.pdf) · [Interactive demo download](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.2.0-Demo.html) · [Reproduction guide](REPRODUCE.md) · [Local API](docs/API.md) · [Hardware studies](hardware/README.md)

## Faster decoding with less GPU energy

On one **GeForce RTX 4070 Ti**, the full path delivered **520.28 decode tokens/s** on Qwen3-0.6B, up **16.74%** from the v1 controller. Average board energy per generated token fell **15.71%**. The comparison used the same W12 model, 128 prompts, generation limit and CUDA runtime. All five paired rounds were faster and used less GPU energy.

| Qwen3 W12 | Prompts × rounds | v1 tokens/s | v2.2 tokens/s | Rate change | v1 J/token | v2.2 J/token | Energy change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | 128 × 5 | 445.67 | **520.28** | +16.74% | 0.4943 | **0.4166** | −15.71% |
| 1.7B | 48 × 2 | 170.19 | **195.56** | +14.90% | 1.3649 | **1.1605** | −14.97% |
| 4B | 48 × 2 | 77.70 | **85.12** | +9.56% | 3.1282 | **2.6945** | −13.86% |

The 1.7B and 4B runs use the first 16 prompts in each of three categories. They provide only two energy readings per method and reuse part of the 0.6B workload. All **3,584 timed responses** across the three models matched their scalar W12 token sequences exactly. This checks consistency with the greedy control. It does not measure answer quality.

**What the numbers cover.** Decode rate excludes the first prediction. Energy uses the GPU's NVML cumulative counter over the same windows, including prompt processing and the first prediction. Measurements exclude model loading, program construction, tokenization and HTTP. Graphs are warm. Board energy excludes the rest of the computer. This is a single-device experiment.

### How much each change contributed

| Path on Qwen3-0.6B | Dispatches per round | Decode tokens/s | GPU J/token |
| --- | ---: | ---: | ---: |
| v1 controller | 4,687 | 445.67 | 0.4943 |
| v2.1 controller | 4,685 | 448.25 | 0.4988 |
| v2.2 width rule alone | 4,687 | 449.62 | 0.4924 |
| New width rule and learned draft | 4,126 | 509.39 | 0.4390 |
| **Full v2.2 with aligned projections** | **4,126** | **520.28** | **0.4166** |

The [controller](docs/WIDTH22.md) keeps the suffix copy when a match exists. Otherwise, a table trained on earlier public v2.0 outputs proposes a continuation. The model accepts correct guesses, commits its correction at the first mismatch and ignores later guesses. The table contains 128 transitions and a default. Its expanded GPU layout costs 4,254,208 bytes. [Aligned projection kernels](verify22.cu) load eight weights per lane while preserving the original accumulation order.

The full-path gain over v1 has a paired 95% speed interval of **+15.125% to +18.391%** across the 128 prompts. Gains depend on the workload. On twelve historical passages the speed improvement was **3.75%** and the energy reduction was **6.33%**. [Study design and limits](docs/EXPERIMENT22.md) · [Audited summary](results/summary-2.2.json) · [Raw 0.6B windows](results/traffic22-0.6B.json)

## Calculator-assisted math

Set `x288_math` to `true` for one integer-valued arithmetic question. Qwen3 proposes a calculation. The parser evaluates it with exact fractions and never executes generated code. Ordinary chat remains the default. The new prompt teaches six problem types. The parser adds support for decimal literals and checked equalities.

| Model | v2.1 correct | New parser on old replies | v2.2 correct | Gained | Lost | Rejected in v2.2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | 20/64 | 20/64 | **24/64** | 9 | 5 | 10 |
| 1.7B | 24/64 | 27/64 | **38/64** | 17 | 3 | 8 |
| 4B | 46/64 | 48/64 | **52/64** | 8 | 2 | 8 |

These are new questions. Both formats ran on the same v2.1 decoder with the same 48-ID limit. A separate integrated run reproduced the new replies on the full v2.2 path, **192/192 complete ID sequences**. Rejections count as misses. A correct integer may hide a mistaken interpretation. The longer prompt can also cost more. On 1.7B, time across 64 generations rose from 4.37 to 5.32 seconds. [Scoring and parser](docs/COACH22.md) · [Frozen cases](docs/HOLDOUT22.md) · [4B expressions](results/arith22-4B.json)

## Earlier releases

[The v2.1 study](https://github.com/LuxuriantTech/X288/releases/tag/v2.1.0) introduced shared decode graphs and a separate calculator option. [The v2.0 study](https://github.com/LuxuriantTech/X288/releases/tag/v2.0.0) covers additional 8B W4, retrieval and independent llama.cpp and ExLlamaV3 measurements. The original measurements remain auditable. Use the matched rows above for direct comparisons.


## Run the checks

From the repository root, CPython 3.12 or newer can check the recorded evidence without a GPU, network or third-party packages.

~~~sh
python -B -S audit.py --manifest
python -B -S -m unittest -v test_serve test_evidence test_probes test_challenges test_controller test_math_mode test_math_audit test_bank test_release21 test_coach22 test_holdout22 test_score22 test_trace22 test_width22 test_campaign22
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
| Policy and experiments | [Controller](width22.py), [chat stop rule](live.py), [questions](holdout22.py), [auditor](audit22.py) |
| Hardware | [SystemVerilog and KiCad index](hardware/README.md), [simulation inputs](rtl/), [P06 engineering reference](hardware/p06/X288-Engineering-Reference-EN.pdf) |
| Earlier work | [v2.1.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.1.0-Archive.zip), [v2.0.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.0.0-Archive.zip), [Complete v1.0.0 archive, including retired files](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v1.0.0-Archive.zip), [original release](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0) |
| Contributing | [Evidence requirements](CONTRIBUTING.md), [release notes](CHANGELOG.md) |

> **Hardware warning.** The v1 logic was simulated separately. The P06 board remains unqualified. Do not fabricate, connect or energize it. There is no physical X288 processor, comparable Blackwell or Vera Rubin system test, MLPerf 405B result, measured rack budget or validated procurement saving.

The original software and SystemVerilog RTL use [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for scope and exclusions. See the [method notes](docs/METHODS.md) for model and algorithm attribution.
