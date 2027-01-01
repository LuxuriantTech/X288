# From 4,096 to 8,192 input tokens

The primary [independent test](README.md) stops at 2,048 tokens to preserve comparability with the previous study. This extension tests the same prefill optimization on longer inputs. It uses a separate resident Qwen3-8B instance with 8,464 positions. Each path gets the same engine, restored matrices, greedy policy and 48-token generation budget. The HTTP service retains its 2,048-token limit.

## Inputs

Each review consists of an instruction, a prefix of a real source bundle and a question. The question stays at the end. Each bundle concatenates files in fixed order with filename headings. The last file can end mid-line. The review concerns the code seen so far. The six topics cover attention buffers, execution lifetime, request handling, measurement integrity, workloads and verification width. There is no repeated filler. Files can recur across bundles. The question stays constant within each pair of lengths.

[The builder](long24.py) reads the original release files as UTF-8 with normalized line endings and spaces out literal chat delimiters in code. It selects a character boundary and one of three section headings that give exactly the requested number of IDs after chat formatting. [The frozen inputs](long-inputs.json) store the number of characters taken, heading and complete token sequence. Reconstruct the text by joining the instruction, the first recorded number of source characters and the question with its recorded heading. The GPU runner requires an exact match to the frozen tokenization.

## Paired order

| Round | Length order | First method at 4,096 | First method at 8,192 |
| --- | --- | --- | --- |
| 1 | 4,096 then 8,192 | v2.3 | v2.4 |
| 2 | 8,192 then 4,096 | v2.4 | v2.3 |

The two methods see the same shuffled six reviews within each round and length. Every request starts with a new KV state. One control per prompt generates one token at a time using the original prefill. Both timed paths must agree with the control, including any early stop. The audit also checks the verifier trajectory, memory allocation, projection count and energy counters. There is no control from a previous release at these lengths.

Each of the eight measured windows covers six requests. The [same estimators](STATISTICS.md) apply within each length. With seed 240821, 10,000 paired resamples draw six families with replacement, carrying both rounds and both methods. Intervals describe sensitivity to the six chosen reviews. The estimates cannot establish accuracy on new tasks, cold model startup time or latency for arbitrary context lengths. The two measured lengths stay separate from the earlier task families and from the document reuse experiment.

## Reproduction

Use the long phase in the [five-campaign guide](REPRODUCE.md). The [raw evidence](results/long.json) records the platform, weight cache, CUDA source digest, controls, timed outputs and window counters. The [CPU auditor](audit240.py) verifies the recorded measurements without running GPU code.
