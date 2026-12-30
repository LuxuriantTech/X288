# Ardoise X288

**Faster greedy decoding with 12-bit weights on a single NVIDIA GPU**

[Engineering report · 11 pages](docs/X288-v1.0-EN.pdf) · [Run the experiments](REPRODUCE.md) · [Raw measurements](results/summary.json) · [Hardware studies](hardware/README.md) · [Versioned downloads](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0)

X288 v1.0 runs all 28 layers of Qwen3-0.6B on one GeForce RTX 4070 Ti. The decoder looks for a recent sequence in the prompt or generated text, proposes what followed it and checks several positions in one pass over the weights. At the first wrong guess it emits the model’s own prediction and discards the rest.

On 12 new passages, this improved 12-bit decoding by **47.3%** while reproducing all 384 greedy tokens from an independent FP32 CPU run. It came within **13.5%** of ordinary four-bit speed. The result depends on how much the model repeats.

![The X288 verification path from prior tokens through a causal check to the accepted output](docs/verification.svg)

## What the tests showed

| Path | New passages, tokens/s | Repeated 1,024-token input, tokens/s | Whole streams matching CPU |
|---|---:|---:|---:|
| W12 | 323.5 | 305.1 | 12 / 12 |
| **W12 with verification** | **476.4** | **778.0** | **12 / 12** |
| W4 | 550.7 | 509.2 | 0 / 12 |
| W4 with verification | 794.2 | 1,318.6 | 0 / 12 |

These are single-stream decode rates after prompt processing. The first column divides 372 decoded tokens by the combined median decode time of the 12 passages. Complete-answer comparisons include the first token. The repeated prompt is a separate workload. It deliberately exposes how much prompt reuse can help.

- **Speed.** Verified W12 beat ordinary W4 on 5 of 12 new passages and all four repeated prompts. Applying the same verification technique to W4 also accelerated that path. The fastest format changed the model’s responses.
- **Fidelity.** At widths 2, 4 and 8, each set of 29,171,712 fixed-input logit values matched the corresponding scalar GPU format bit for bit. W12 matched 192 of 192 CPU top choices. W4 matched 141.
- **Task accuracy.** The model returned the exact requested crate label on just 1 of 16 questions in every GPU mode and in CPU Transformers. Matching the reference can reproduce its mistakes. [Inspect every answer](results/lookup.json).
- **Energy.** At 1,024 repeated input tokens, W12 verification reduced GPU energy from 0.646 to 0.404 J per output token. Window-average power rose from 178.6 to 229.6 W. These short measurements exclude the rest of the machine.
- **Concurrent requests.** Eight independent streams achieved 2,125.1 W12 tokens/s in aggregate, or 265.6 per stream. This separate experiment runs without prompt lookup. [Batch evidence](results/batch.json)

## Audit the result in seconds

From the repository root, use Python 3.12 or later. These two commands need no GPU, packages, model download or network connection.

~~~sh
python -B -S audit.py --manifest
python -B -S test_x288.py
~~~

For inference, follow the [isolated setup](REPRODUCE.md) and set the local checkpoint path. The tested platform is Windows x64, CPython 3.14.11 and NVIDIA driver 621.47.

~~~powershell
python -B -S generate.py --model-dir $model --route v1 --tokens 24 --prompt "What is the capital of Belgium? Reply with just the name of the city."
~~~

The measured example returned **Brussels**. Use **w12kv8** for the scalar W12 control. The default **v1** path uses a bounded split-plane 12-bit encoding for matrices, FP16 keys and eight-bit values. The **w4kv6** and **w4reuse** paths use grouped four-bit weights, an eight-bit embedding and vocabulary head, eight-bit keys and six-bit values. They require at least 128 input tokens.

## What this project is

The measurement target is a real NVIDIA GPU. X288 is the name of the inference implementation and an experimental accelerator design. CUDA kernels, cuBLAS and cuDNN execute the model. The digital design is tested separately in simulation. No manufactured X288 chip exists.

The [independent B200 study](https://github.com/emmanuelalo52/Qwen3-0.6B-megakernel-on-Blackwell/blob/main/megakernel_dynamic/README.md) reports 825 microseconds per normalized step on a short request. Verified W12 took 2,361 microseconds on the same prompt and length convention here. Differences in hardware, precision and implementation prevent a controlled comparison. No matching Vera Rubin run or MLPerf 405B result is available.

> **Hardware warning.** The [P06 KiCad project](hardware/p06/README.md) is a preliminary design. Do not manufacture, connect or energize the board. The connector, package, input protection, component clearance, cooling and PCIe channel still require qualification.

## Explore the implementation

| Area | Entry points |
|---|---|
| GPU execution | [Model engine](engine.py), [wide verifier](wide.py), [CUDA verification kernels](reuse.cu), [attention](decode.cu) |
| Measured results | [Primary campaign](experiment.py), [per-request data](results/run-10101.json), [summary](results/summary.json) |
| Reference and validation | [Frozen prompts](holdout/README.md), [fixed-input oracle](oracle/README.md), [trace reconstruction](replay.py) |
| Hardware | [Commit controller](rtl/x288_commit.sv), [12-bit reader](rtl/x288_w12.sv), [exploratory blocks](hardware/blocks/README.md), [schematics](hardware/p06/X288-Engineering-Reference-EN.pdf) |
| Development | [Architecture and limits](docs/ARCHITECTURE.md), [reproduction guide](REPRODUCE.md), [contribution guide](CONTRIBUTING.md) |

## License and attribution

The original software and SystemVerilog RTL are available under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for scope, separate materials and acknowledgments. The design builds on [prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding) and [speculative inference research](https://proceedings.mlr.press/v202/leviathan23a.html). This is an independent project. NVIDIA and the model authors have not endorsed the results.

