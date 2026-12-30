# Adaptive verification and CUDA graph reuse

The [v2.1 benchmark](../speed_bench.py) tests a single W12 Qwen3-0.6B model on one RTX 4070 Ti. The model stays resident. Each request uses one sequence, a 512-position allocation with eight verification lanes, FP16 keys and 8-bit values. The public API allocates 2,320 positions for longer prompts. The benchmark excludes HTTP and network time. Development used v2.0 requests. The [128 new questions](EVALUATION.md) were frozen before these measurements.

## What changes in the executable

A [controller](CONTROLLER.md) selects the next block using remaining budget, recently committed tokens and matching suffix length. The first generated ID comes from prompt evaluation. The controller sees only previously committed tokens and the preceding decision. One, two, four and eight are the available widths. Speculation ends on a mismatch, at the budget or at the first chat end marker. The GPU supplies the correction token. The next block overwrites any invalid speculative cache positions.

In [wide.py](../wide.py), each DecodeBank belongs to one engine, one CUDA stream and one lifetime. The key is the full immutable route plus verification width. A new split count therefore gets its own graphs. Prefill captures still depend on length. During W12 decode, the active cursor comes from the control buffer. The bank reuses these executable graphs across lengths and appends a copy of the first eight 32-bit control words to page-locked host memory. The host waits on that stream before consuming the words. It never polls for a partial write. The ordinary path synchronizes and performs a separate read into a fresh array. Close dependent programs before closing the bank.

The [backend](../backend.py) keeps the last eight prompt lengths and drops the oldest prefill plan on eviction. All API policies share the new bank. The benchmark also exercises an unshared route for the historical comparison. No model checkpoints, CUDA arithmetic kernels or quantization rules changed in this release.

## Warm and changing-length measurements

1. Encode single-user, non-thinking chat requests. Group by input length. Shuffle the sorted lengths with seed 21037. Warm the runtime on a historical prompt with a separate graph. Start the changing-length run with an empty bank.
2. On the first question at each length, alternate which of v1 and v2.1 goes first. Evict the prefill plan between arms. Time program construction, including plan creation and warmup. Also measure from construction through generation and ID collection, before teardown. The new bank persists across lengths. The control builds independent graphs. Every length misses the cache once with the model resident. This experiment excludes process startup.
3. For the warm run, prepare both programs, warm each available width and measure one scalar reference per request. Run three passes of four policies. Shuffle once per question with seed 21037 plus the original zero-based question index. Rotate by one position per pass. The three rotations reduce order effects without fully balancing four positions.
4. Compare the complete output of every timed run with its scalar reference, including the first end marker when present. The same 48-ID limit applies to every route. The speed study uses ordinary chat on math questions. The independent arithmetic study also tests two different chat formats.

| Published label | Width choice | Control transfer |
| --- | --- | --- |
| Scalar | Always one | Separate |
| v1 | Original four or eight with a shorter tail | Separate |
| LiveWidth | v2.0 adaptive method | Separate |
| New rule only | v2.1 controller | Separate |
| X288 v2.1 | v2.1 controller | Pinned, in graph |

## Reading the numbers

Pooled decode rate divides all IDs after the first by total decode seconds. It includes a terminal ID if one occurs after prefill. Per-request wall time spans prefill through ID retrieval. For each policy the table uses the median wall time within a question before reporting the median and nearest-rank 95th percentile across questions. The scalar control has one observation. Dispatch counts use one deterministic pass.

For equal work, speed change is 100 × (baseline time / new time − 1). In [audit21.py](../audit21.py), a paired bootstrap samples whole questions with replacement, averaging repeated decode times inside a question first. The interval uses the 50th and 1,950th sorted values from 2,000 draws with seed 2101. Setup comparisons similarly resample lengths. An interval crossing zero leaves the direction uncertain. This interval covers variation across these cases, without estimating device-to-device or day-to-day uncertainty.

Energy uses the NVML cumulative device counter, independently of the 128 warm comparisons. Each window contains the original 12 fixed 256-ID prefixes and 32 generated IDs per prefix. The three methods rotate over three rounds after warmup. The median GPU joules per output ID includes prefill. Readings include other device activity and exclude the rest of the computer. These short windows cannot establish a rack power budget.

The [offline checker](../audit21.py) reconstructs the longest matching suffix, nearest tie, repeated candidate and first mismatch from the prefix and scalar IDs. It checks recorded overlaps, dispatches, ordering, stop markers, timing boundaries, API sample and all energy-window outputs. [tokens21.py](../tokens21.py) adds the pinned tokenizer comparison. Both operate on recorded results. A hardware rerun requires the environment in [REPRODUCE.md](../REPRODUCE.md).


## Follow-up with the serving allocation

The [serving experiment](../serving_bench.py) was added after the initial results. The short energy windows varied widely and the per-length test deliberately excluded cache hits. We retained both first measurements. This follow-up uses the same questions and cannot provide a second independent sample.

The model stays resident in the 2,320-position arena. Three runs per configuration traverse the 128 questions in file order, without grouping by length. Each starts with an empty shape cache. The order of the three configurations rotates once per round. Each call times the actual Python backend from message input to reply, including tokenization, misses, eviction, generation and text decoding. Model loading, HTTP, client latency and calculator assistance are excluded.

| Configuration | Policy | Decode graphs | Recent prefix lengths |
| --- | --- | --- | ---: |
| Original | v1 | Separate | 2 |
| Shared | New controller | Shared with pinned status | 2 |
| Expanded | New controller | Shared with pinned status | 8 |

A hit reuses a prompt program of the same length. The engine always evaluates the new prompt. It does not reuse an earlier answer or its KV state. The [auditor](../service_audit.py) recomputes cache hits and compares all returned texts, counts and stop reasons across nine streams. Each median and p95 uses the middle of the three timings per question. Pooled means use all 384 calls per arm. Benefit depends on how often lengths recur and how much memory is available for additional graphs.

The longer NVML follow-up uses eight cycles through the same twelve passages per window, for 3,072 generated IDs. The arena also changes from 512 to 2,320 positions. All three methods use the same arena within each experiment. These two changes and any background GPU activity limit direct comparisons between experiments.
