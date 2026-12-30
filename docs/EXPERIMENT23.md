# How to read the v2.3 measurements

The primary comparison is **nova against vector** on identical prompts, weights, cache format and stopping criteria. The study measures steady-state, single-request inference with one physical RTX 4070 Ti. The [runner](../campaign23.py) collects the records. The [auditor](../audit23.py) recomputes the scores, and the [replay](../trace23.py) checks the sequence of verifier decisions without a GPU.

## What changed

| Method | Candidates | Multi-position matrix loads | Prefill weights |
| --- | --- | --- | --- |
| `v1` | Historical local copy | Original W12 | Restore each time |
| `vector` | Width22 + 128-entry prior on a miss | Aligned W12 or original W4 | Restore each time |
| `draft` | Width22 + Draft23 | Same as vector | Restore each time |
| `nova` | Width22 + Draft23 | Aligned W12 or new aligned W4 | Retain whole matrices up to 1 GiB |

Each method starts with a normal prefill, then the model checks proposals before exposing any new output. It accepts a matching prefix and the first correction. Greedy generation stops at the first chat end marker or a total of 48 IDs. The scalar control generates one ID per step with the same model representation. Scalar runs precede timed windows. Their primary role is checking output identity.

The W12 path uses the existing aligned kernels. On 8B the earlier policy is a **port to this release's W4 short-prompt path**. The earlier W4 K8/V6 path required at least 128 input IDs. This study uses K16/V8 on all models, with no padding to 128. On 8B the transformer matrices use groupwise W4 with half scales for groups of 32. The embedding and separate output head use W8 with groups of 128. See the [projection implementation](PROJECT23.md). No FP16 or BF16 quality comparison is implied.

### Identifying contributions

- Comparing `draft` to `vector` isolates the proposal change. Both use the same prefill path, model representation, verifier width rule and projection kernels.
- Comparing `nova` to `draft` on 0.6B isolates prefill reuse. Both use identical decode kernels. Any difference in decode-only speed here is a useful noise check.
- On 8B this second comparison changes both prefill reuse and the W4 verifier. The decode timer excludes prefill. The energy window includes both, so an energy difference cannot be attributed entirely to one component.
- The 1.7B and 4B checks retain only the two main methods. All methods use a shared resident engine. During timing, the extra cached matrices occupy memory even when a baseline bypasses them. Cold process costs and memory pressure on machines with less free memory can change the outcome.

### Memory trade-off

The [cache planner](../cache23.py) queries free device memory after allocation of the packed model and its arenas. It preserves 2 GiB of reported headroom at that instant and uses up to 1 GiB of the remainder. It walks the layers in order, admitting whole QKV, attention output, gate/up and down matrices when they fit. Each uses the existing restoration kernel. Later prefill graphs can reuse the resulting FP16 buffers. Other weights follow the original path. This cache holds model weights only. No user prompt or per-request attention state is reused.

The recorded engine bytes sum explicitly allocated engine buffers before the prefill cache, draft tables and graph capture. The cache byte count is an incremental allocation. Neither number is total device occupancy. Runtime, libraries, display memory, fragmentation, and transient allocations also consume memory. The API uses a larger context allocation than the 512-position benchmark.

## Independent prompts and protocol

The [evaluation set](HOLDOUT23.md) lists 128 new requests. It covers English coding, conversation and integer word problems. The draft is based on 592 previously published model responses. Those records include v2.2 outputs, so historical replay cannot substitute for fresh measurements. [Draft23](DRAFT23.md) details the fitting procedure. No answer key or case ID enters the CUDA candidate selection.

| Checkpoint | Cases | Math / code / chat | Ordered methods in round one | Rounds | Timed outputs |
| --- | ---: | --- | --- | ---: | ---: |
| 0.6B | 128 | 64 / 32 / 32 | v1, draft, vector, nova | 4 | 2,048 |
| 1.7B | 32 | 16 / 8 / 8 | vector, nova | 2 | 128 |
| 4B | 32 | 16 / 8 / 8 | vector, nova | 2 | 128 |
| 8B | 64 | 32 / 16 / 16 | draft, vector, nova | 3 | 576 |

The smaller sets take the first quarter or half of the cases within each category. They overlap with the larger set. They are transfer checks with the same domain mix. Prompt difficulty and weight precision vary between model sizes. Read differences within a row.

Each model loads once in its own process. The runner captures graphs per shape and method, checks the first position of a 256-ID historical prefix and obtains separate scalar completions. It warms each size and timed method with a 10-token limit. Within a round all methods see the same deterministic shuffle, seeded with 230053 plus the zero-based round index. The starting method rotates by one place. Every method appears once in every time slot. Temperature samples bracket each window. Desktop activity, clock behavior and start temperature may still differ between windows. No power cap or clock change is part of the protocol.

## Denominators and timing boundaries

Let **N** be generated IDs in a window, including any terminal marker. Let **Q** be the number of requests. The first ID comes from prefill.

| Metric | Computation over matching windows |
| --- | --- |
| Decode IDs/s | Sum of (N minus Q) divided by summed host-observed decode seconds |
| Request-stream IDs/s | Sum of N divided by summed wall seconds for complete warm request windows |
| GPU J/ID | Sum of NVML counter differences in millijoules divided by 1,000 and by total N |
| Average prefill | Mean time from starting the request through receipt of the first token |
| p95 request time | Sorted request wall times at the nearest rank, pooled across rotations |
| Relative change | 100 times the new value divided by the control, minus 100 |

The decode interval includes dispatch, verification and status synchronization. The request-stream timer includes prefill, Python iteration, decode and final result reads. Both exclude tokenization, loading, first compilation, warmup, HTTP and converting the output to text. NVML covers each complete request window. The readings include other work using the board. There is no idle subtraction or wall-socket meter. No category-level energy values are inferred.

The paired interval uses 2,000 resamples of whole prompts with replacement and seed 2101. Average each prompt's decode times across rotations before resampling. Use the same prompt indices for both arms and compute the ratio of summed times. The interval spans sorted draws 50 and 1,950, counting from one. It describes variation across this set of prompts. Energy has only two to four measured windows per arm. The report therefore provides the observed changes for each round. It does not derive an energy interval by pretending that every request has a meter reading.

The sensitivity check ranks requests by old minus new mean decode time, removes the three largest absolute time savings, then recomputes the ratio of the remaining sums. It is descriptive. All prompts contribute to the headline score.

## Follow-up with a larger generation budget

The first 8B run showed only four terminal markers among 64 requests under the 48-ID limit. This motivated a separate exploratory [256-ID test](../long23.py). It uses the first four cases from each category, a total of 12 previously seen requests. The serving arena holds 2,320 positions. Two rounds alternate the order of the v2.2 W4 policy and v2.3. Each round uses a common shuffle seeded with 230256 plus its index. Scalar controls, a short warmup and the same timing and energy boundaries apply. The 48 timed outputs are reported separately from the 2,880 primary outputs. This follow-up tests the effect of longer runs on these prompts. It is not a new held-out population.

## Checking accuracy and failure modes

For every timed output the runner requires identical IDs to the matching scalar result. The audit checks the interval order, end marker, trace, proposal source, width, overlap, committed count, dispatch totals and timing boundaries. First-position logits are compared by digest at widths 2, 4 and 8. This limited numerical probe complements the full-sequence comparisons. It cannot prove identity for every possible input.

Ordinary math replies count only when a stop marker is present and the trimmed decoded text equals the canonical integer. After measurement the existing [Coach22](COACH22.md) translates the same questions into expressions, with a separate 48-ID allowance and a restricted evaluator. The runner checks these against fresh scalar generations on the assisted prompts. Invalid or truncated expressions are rejected. A valid expression can still represent the wrong operation. Recheck all tokenized prompts and rendered math responses with [tokens23.py](../tokens23.py). The offline audit alone has no tokenizer. Programming and conversation outputs are checked for token parity only.

The [HTTP probe](../probe21.py) tests model identity, repeated prompts, calculator mode, a one-token cap, an invalid request and usage accounting over loopback. The archived HTTP responses are separate from the benchmark. See [REPRODUCE.md](../REPRODUCE.md) for all commands.
