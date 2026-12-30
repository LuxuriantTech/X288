# Contributing to X288

Start with the [reproduction guide](REPRODUCE.md). Small changes should contain the problem, the affected code, the test that catches the issue and the observed result. Keep implementation and performance claims separate.

1. Run **python -B -S test_x288.py**. Use **python -B -S audit.py --manifest** on the unmodified release to verify the baseline. A changed checkout will naturally differ from the release manifest.
2. For a CUDA change, compare complete token streams with the matching scalar path. Include one rejection, one repeated span and a generation ending inside a block. For a new format, include rounding, range and overflow tests.
3. For throughput, supply the GPU, driver, runtime, precision, model revision, input and output lengths, load, number of processes and timing boundary. Publish failures as well as improvements. Distinguish single-stream latency from concurrent throughput.
4. Test logic changes with the supplied simulation or elaboration procedure. Do not treat generic cell counts or simulation as silicon results.
5. Keep weights, credentials, private prompts, host paths and generated dependency trees out of the repository. Use synthetic, redistributable fixtures. Avoid modifying existing evidence in place.

The fixed passages are public now. A proposal tuned on them needs a new, independently frozen evaluation. Do not submit confidential material, proprietary foundry data or content you do not have permission to publish.
