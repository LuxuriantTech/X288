# X288 v1.0 architecture

## Boundary of the implementation

The inference engine targets **one specific checkpoint**, Qwen3-0.6B at revision c1899de289a04d12100db370d81485cdf75e47ca. This repository implements the serving path and experimental hardware blocks. The trained parameters come from Qwen. The [loader](../model/qwen.py) verifies the four model files and checks that the two serialized copies of the input and output embedding agree.

The actual hardware used in the experiments is an NVIDIA GeForce RTX 4070 Ti. [The driver wrapper](../device.py) compiles CUDA source using NVRTC and captures graphs on one nonblocking stream. The measured implementation uses [cuBLAS](https://docs.nvidia.com/cuda/cublas/index.html) and [cuDNN](https://docs.nvidia.com/cudnn/latest/operations/Attention/) for dense projections and attention. The custom code targets at most compute_89 virtual ISA. Native Blackwell and Rubin performance remains untested.

## From prompt to next token

1. Python tokenizes text or reads a fixed array of input IDs. [The engine](../engine.py) allocates the control buffer, per-layer key/value storage, activation arrays and shared scratch space. The control buffer holds the current position, arithmetic flags, length and token IDs.
2. Prompt evaluation uses FP16 matrix products, a causal attention plan, per-head normalization, rotary positions, residual additions and a gated SiLU MLP. A layer restores its packed projection to scratch for a matrix product. The output head scores the final prompt state, then a two-stage reduction selects the first output token.
3. [The wide program](../wide.py) can decode a single new token, verify several proposed positions, or process independent inputs of the same length. It captures one graph per selected width. Every graph runs all 28 layers and the tied 151,936-way output projection. Each model layer has 16 attention heads and eight KV heads of dimension 128. The hidden dimension is 1,024 and the MLP dimension is 3,072.
4. Greedy choice uses the lowest ID on a tie. The CLI decodes a fixed horizon into IDs and clips visible text at the first chat end marker. The fixed horizon makes timing repeatable. It can include work after a complete answer. The engine is intended for experiments, without a network service, request queue or stochastic sampling.

## How verification preserves the scalar result

The [lookup kernel](../reuse.cu) searches the committed prefix for the longest earlier match to the current suffix, up to 24 tokens. The latest candidate wins a length tie. Overlapping matches can wrap around a period. If there is no match, the kernel repeats the last token as a guess. No expected output, external draft or additional trained model enters this path.

If the cursor is at position p and the width is B, the kernel computes B rows. The first is the current uncached token. The next B−1 rows are tentative guesses. The projection kernel reads a packed group once and uses separate FP32 accumulators with the scalar reduction order. Attention row j sees positions through p+j. Earlier rows never read later guesses.

The first row's prediction is valid because its input is already committed. Every subsequent prediction is valid while all earlier guesses agree. The controller emits the matched prefix plus the first replacement, or the final model prediction when every guess agrees. The remaining horizon caps the result. Unaccepted cache rows are outside the next valid history and are overwritten before use. The next cursor is the final emitted token, which has yet to enter the cache.

The host reads an eight-word status header after a verification graph. It chooses the next width and queues another graph. Initially it chooses four positions, or two from 4,096 input tokens onward. A full pass permits eight positions next time. The remaining output length can reduce this width. After four one-token advances on a long prompt, up to six scalar calls give the lookup path a break. [The independent replay](../replay.py) checks these decisions using only earlier IDs at each lookup.

The CPU reference and the W12 path need not produce identical logits. We check three different relationships.

- Comparing fixed continuations to FP32 Transformers quantifies the effects of weight, activation and cache precision.
- Comparing the wide GPU logits to scalar GPU logits checks the change in execution order. Each path is compared with its own weight and cache format.
- Comparing free greedy outputs catches drift from earlier decisions. The new passages were frozen before reference generation. The original task check tests strict response correctness separately.

## Numeric formats

| Property | W12 path | W4 path |
|---|---|---|
| Matrix storage | 12 bits in a byte plane and a nibble plane | Signed groups of 32 with FP16 scales |
| Embedding and output head | W12, tied | W8, tied, groups of 128 |
| Key / value storage | FP16 / 8-bit | 8-bit / 6-bit |
| Bytes per KV row per head | 392 | 236 plus 512 bytes per head for gains |
| Initial gain fit | None | First 128 prompt rows |
| Final logits | FP32 | FP32 |

W12 is a bounded representation designed for this checkpoint. The encoder converts to FP16, rounds the lowest three fraction bits to nearest even and removes a redundant exponent bit. It rejects nonfinite inputs and values that would round to magnitude two. It changes 772,765 of 595,984,384 distinct matrix elements relative to FP16, with a maximum absolute change of 2^-22. These figures concern weight values. They are separate from equality of verified and scalar W12 logits.

The multi-method experiment reserves enough space for the largest cache variant. The portable CLI reserves the chosen format. [The allocation policy](../policy.py) accounts for 16-row alignment. The displayed per-row sizes exclude scratch buffers and graph overhead.

## Parallel requests and hardware

The [batch test](../batch.py) reuses the same multi-vector projection across independent streams. It keeps separate token histories, cache regions and W4 gains. The prompts are evaluated sequentially and all streams advance one token at a time in lockstep. The measured group widths are 1, 2, 4 and 8. The implementation uses one host thread and a single CUDA stream.

The [hardware studies](../hardware/README.md) include a 512-bit W12 tile reader and an 18-bit token commit circuit. Neither accelerates this CUDA run. The two designs still need integration, a memory interface, physical mapping, timing closure and measured power.

## Related work

[Prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding) motivates reuse of earlier text. [Leviathan, Kalman and Matias, ICML 2023](https://proceedings.mlr.press/v202/leviathan23a.html) describe speculative inference more generally. This implementation addresses greedy verification only. The original code and benchmark records here do not establish priority, freedom to operate or vendor endorsement.
