# How to read the v2.2 tests

The target is lower board energy per generated ID and higher decode throughput than the v1 controller on the same device, with exact preservation of greedy W12 output. [campaign22.py](../campaign22.py) takes both measurements during the same stream of prompts. [audit22.py](../audit22.py) recalculates the comparisons from the recorded windows.

## Data separation

- **Fitting.** The 128-entry transition prior uses 5,314 observations from the 240 v2.0 completions. [test_width22.py](../test_width22.py) rebuilds the mapping and checks the dense representation. Every public record is a project-authored benchmark input or model response.
- **Development.** The v2.1 traces guided selection of the width rule and fallback table size. A fixed historical prefix was used for projection experiments. Earlier math errors informed a six-example prompt. No fresh score determined those choices.
- **Measurement.** The [frozen 128 requests](HOLDOUT22.md) cover 64 arithmetic, 32 coding and 32 conversation prompts. Each runs in ordinary chat mode during the speed test. Only the separate arithmetic study grades answer quality. Once published these questions become development data for future work.

## Five matched methods

| Name | Block width | When the last token is new | W12 projection |
| --- | --- | --- | --- |
| `v1` | Historical full-block rule | Repeat the token | Original |
| `adaptive` | v2.1 probe rule | Repeat the token | Original |
| `width` | v2.2 rule alone | Repeat the token | Original |
| `prior` | v2.2 rule | Learned transition | Original |
| `vector` | v2.2 rule | Learned transition | Aligned loads |

Each uses the same W12 weights, FP16 keys, 8-bit values, single-stream execution, 512-position arena, eight available lanes and 32-byte pinned status transfer. The v1 comparison uses the older controller inside this common runtime. It does not compare the wall time of two installations from different release dates.

The [width and fallback rules](WIDTH22.md) produce candidates. The existing greedy verifier remains responsible for every committed ID. Verification stops at the first incorrect prediction, an end marker or a 48-ID cap. All methods are compared with one scalar generation per question, including any terminal ID. The [trace replay](../trace22.py) checks the selected width, longest suffix, tie resolution, fallback, correction position and stop boundary independently of CUDA. Matching scalar W12 is a consistency check. It cannot establish semantic correctness or fidelity to the unquantized model.

## Aligned projections

[verify22.cu](../verify22.cu) reads a lane's eight weights from the existing low and high planes with an aligned eight-byte and four-byte load. Each lane reads eight activation values in a sixteen-byte load. The two four-value dot products accumulate in the original order, followed by the same warp reduction. The two- and eight-position paths reconstruct paired half values with byte permutations. The four-position path uses the original bit masks with a two-iteration unroll. The GPU pilot compared both unpackers, two unroll factors and 64, 128 and 256 threads per block on a prior 256-ID prefix. Each variant used five timed series of nine decode steps after warmup. That pilot selected kernel layouts only.

The new code keeps the same weight format. It requires compatible W12 dimensions divisible by 256. A dense 151,936 × 7 table takes 4,254,208 bytes per resident engine. Candidate lookup runs only where the suffix is missing. To check for arithmetic changes, each model also records SHA-256 digests of the first row of 151,936 FP32 vocabulary scores on one fixed prefix at widths two, four and eight. The aligned and original rows must agree. These probes cannot prove equality on every possible input.

## Timing and energy

For 0.6B each of five methods runs every request in five rounds. Within a round all methods use the same seeded permutation. Each successive round rotates the starting method so each appears once in every position. Each 128-request window runs without overlap. Every length has a prepared prefill graph and all methods have been warmed. Tokenization, program construction, HTTP, scalar checks, reading the counter and writing results are outside the timed interval. The service uses a larger arena and an eight-length cache. Benchmark throughput does not predict service latency on cache misses.

The 1.7B and 4B checks use only v1 and the full path in two counterbalanced rounds on the first sixteen prompts per category, 48 total. They test transfer across sizes on this GPU. They reuse part of the 0.6B workload and provide fewer independent energy readings. A separate 0.6B check uses the twelve historical 256-ID prefixes, repeated eight times with 32 output IDs in each request. The order is v1, vector, vector, v1. The historical workload is not a new held-out sample.

- **Decode IDs/s** divides the total IDs after each initial prediction by the sum of decode seconds. The wall rate in the summary includes all output IDs and the entire window time.
- **GPU J/ID** divides the change in the NVML cumulative millijoule counter by 1,000 and all generated IDs, including the first prediction and any end marker. The reported figure averages equal-work windows. It includes prompt processing. It cannot be split by category or applied to the entire computer.
- **Speed gain** is 100 × (old decode time / new decode time − 1). A positive result is faster. **Energy change** is 100 × (new J/ID / old J/ID − 1). A negative result saves energy.
- The paired speed interval resamples whole prompt pairs 2,000 times with seed 2101 after averaging repeats within each question. It reflects prompt mix, without measuring between-device or between-day uncertainty. For energy, inspect each matched round. The sample unit is the full window. Per-token confidence intervals would overstate the available evidence.

All windows run on one Windows PC with a GeForce RTX 4070 Ti. No clock or power limit was changed. NVML covers other activity on the GPU. Device temperatures are recorded at each boundary. No wall meter, controlled thermal chamber, server hardware, independent replication or MLPerf submission was used.

## Arithmetic and the serving path

[arith22.py](../arith22.py) compares the old and new prompt and evaluator with a fixed v2.1 decoder, a 48-ID cap and required end marker. [score22.py](../score22.py) also scores the previous raw replies with just the new parser to separate formatting recovery from changes in generated text. [cross22.py](../cross22.py) then reruns the new arithmetic prompts on the complete v2.2 decoder and verifies every output ID in the offline audit. See [the math method](COACH22.md) for parsing details. A correct integer can result from a wrong interpretation. The denominator always includes invalid or truncated answers.

Reproduction commands are in [REPRODUCE.md](../REPRODUCE.md).
