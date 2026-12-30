# How to read the v2.0.0 measurements

All GPU results come from one Windows machine with a 12 GB GeForce RTX 4070 Ti. Different protocols answer different questions. Do not mix their denominators.

## Fixed passages and the v1 calculation

The [12 raw passages and CPU reference](../holdout/README.md) were frozen before v1 generation. They are public controls in v2. Each request starts with 256 exact token IDs. Prompt processing produces the first output. The remaining 31 positions determine the fixed decode rate. The call continues through any chat end token to keep the horizon fixed.

For the historical calculation, [v1-times.json](../results/v1-times.json) retains three raw decode times per method per passage in each of runs 10101 to 10103. Each source digest refers to the corresponding results/run-*.json in the [original v1.0.0 distribution](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0). Take the median within each run and then the median of those three medians. Sum the scalar times and divide by the sum of v1 times for a pooled speed ratio. Rank scalar minus v1 time to calculate the share of total savings. This is a descriptive ranking after observation.

The [new scale experiment](../scale.py) randomizes the order of methods and passages in each trial. The numerator is 372 decoded tokens, divided by the sum of the 12 median decode times in seconds. Each model and precision starts its own process. The writer rejects a disagreement between the three policies before retaining a common sequence. That collection-time check is distinct from the separate per-method raw IDs retained in the chat study. The CPU reference applies only to 0.6B. For the other sizes, agreement means the policies produced identical IDs at the same precision.

The pilot is the **v2** entry in scale results. It decays prior successful proposal and trial counts by a factor of 0.65. A full pass has one extra model prediction without a draft to check. A miss ends the tested prefix. A run of misses can trigger up to three scalar calls. This fixed-horizon pilot predated the optional end-token branch, which is disabled for this protocol. The release preserves the slower pilot as evidence.

## Stop-aware requests

The [workload generator](../workloads.py) gives 60 Python output questions from 20 templates, 20 open coding prompts, 80 arithmetic questions from 20 templates and 80 conversational requests. These are authored scenarios with reused templates. No real user logs enter the benchmark. The program groups requests by encoded length, runs warmups, shuffles lengths and randomizes method order within each case with seed 2206.

The scalar path reads the same status header after each step that the two verification policies read after each block. This provides a common end-token rule. The v1 policy tries four positions and widens to eight following a full block. It narrows near the horizon. The chat experiment uses **live** for the second adaptive policy. Its estimate starts at 0.5. After a non-scalar pass the new observed fraction gets 40% weight. A full block of at least four or a rate of 0.74 permits width eight. A rate below 0.19 tries width two. Four consecutive misses trigger a scalar step. The controller never reads the future continuation, prompt family or answer key.

The 48-ID limit includes the first generated ID and any end marker. The decode rate divides 10,684 IDs by total decode time. Whole-request rates include all 10,924 IDs. Input IDs are ready in host memory when timing starts. Upload, prompt processing, generation and final transfer are included. Model loading, graph construction, string tokenization, detokenization and HTTP are outside these timers.

There is one timed request per prompt and method. The paired resampling exercise draws 2,000 replicates, with replacement inside four strata. Variations of one numeric template stay together. The two open-ended sets use individual prompts. The interval describes the resampled workload mix. It gives no estimate of run-to-run variance, future model families or machines.

## Answer checks

The [retrieval test](../retrieval.py) repeats the original 16 questions with 12 or 64 records per list and an eight-token cap. Exact scoring strips outer whitespace only. The restricted trial selects the best first-token logit among the eight valid letters. The required section is never supplied separately to the decoder.

For the 140 numeric chat prompts, the required response is one exact integer and no prose. A zero score means the answers failed that contract within the output budget. It does not establish that the model never computed a correct number. One hundred open prompts are ungraded.

1. [Integer probe](../integer_probe.py) permits digits only, plus end markers after the first digit. It stops at five characters. This can force additional digits when the model would otherwise emit punctuation.
2. [Transfer probe](../transfer.py) forces only the first digit. Greedy generation then ends at the first non-digit or the same five-character cap. It repeats the earlier 140 cases and compares both formats on 80 different numeric variants.
3. [Instruction probe](../instruction.py) compares ordinary chat with a system instruction and three worked examples together. The 80 further inputs use different values in the same template families. Both paths use scalar W12 with a 16-ID cap. This measures the joint intervention. It does not isolate the effect of examples alone.

These follow-ups were chosen after observing problems in the original run. The two extra sets test within-template transfer. They are separate from the 240 primary requests. The scripts never execute model-generated code.

## Independent runtimes

The [llama.cpp harness](../peers/llama.py) sends fixed IDs to a single loopback slot with prompt caching disabled. Its Q8_0 GGUF is a separate quantization of Qwen3-0.6B. The server reported 29/29 layers offloaded. The first experiment lacked a sufficient log to verify this fact and was excluded. The repeat explicitly selected CUDA0. The fixed-length request asks llama.cpp to ignore EOS, which can affect sampling when an end marker is competitive. We report the measured loopback request time and the sum of server prompt and generation timers separately.

The [ExLlamaV3 harness](../peers/exllama/README.md) loads the original BF16 checkpoint into an FP16 inference path, with a CPU embedding and a Python generation loop. Its appendix pools all trial times. The three-engine comparison uses the same median-per-prompt estimator for each engine. Divide 384 by the sum of the 12 median request times in seconds. No shared harness removes differences in runtime, representation or HTTP. These configurations provide local controls only.

## Energy and hardware

The [NVML measurement](../meter.py) uses a separate twelve-passage run with end-marker handling, following warmup. Each of three rotated rounds measures one window per method and 384 output tokens per window. GPU energy per token is the counter difference in millijoules divided by 1,000 and the output count. Power is the corresponding joule difference divided by elapsed seconds. The summary takes medians across the three windows. Host power, cooling and wall power are unmeasured. These windows are not the chat timing sample.

The [digital logic and board files](../hardware/README.md) are historical studies. The hardware does not implement the v2 chat service. No measured inference result comes from a manufactured X288 chip.

## Sources and scope

The loader accepts the pinned official [0.6B](https://huggingface.co/Qwen/Qwen3-0.6B), [1.7B](https://huggingface.co/Qwen/Qwen3-1.7B), [4B](https://huggingface.co/Qwen/Qwen3-4B) and [8B](https://huggingface.co/Qwen/Qwen3-8B) models. Model geometry is validated before GPU allocation. The four-bit path retains an eight-bit embedding and vocabulary head. The K8/V6 path uses a 128-token calibration prefix and is excluded from short-form chat serving.

The method draws on [prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding) and [speculative inference research](https://proceedings.mlr.press/v202/leviathan23a.html). It uses greedy decisions, without a second draft model. Relevant runtime references include [llama.cpp server parameters](https://github.com/ggml-org/llama.cpp/blob/b13368/tools/server/README.md), [ExLlamaV3 generation](https://github.com/turboderp-org/exllamav3/blob/v1.7.6/examples/generation_loop.py) and [NVML device queries](https://docs.nvidia.com/deploy/nvml-api/group__nvmlDeviceQueries.html).
