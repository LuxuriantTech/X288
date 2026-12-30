# Aligned W4 projection

[project23.cu](../project23.cu) implements the W4 matrix projections used when checking multiple candidate positions. It shares a warp's packed weight reads across two, four or eight positions. The baseline is the W4 specialization of [many](../reuse.cu). The W8 language model head uses its existing path.

## Launch contract

The entry points `aligned_2_4`, `aligned_4_4` and `aligned_8_4` use the same seven arguments as their corresponding `many` kernels. Concatenate the source after [verify22.cu](../verify22.cu) in the existing NVRTC translation unit. It uses the project half conversions and warp reduction. The target must support PTX packed half subtraction.

Use one-dimensional blocks containing a whole number of 32-thread warps. A 64-thread block handles two output rows. Set grid X to the ceiling of `m * 32 / blockDim.x`. No shared memory or block-wide barrier is required. Each warp checks its output row before calculating offsets. The model path expects positive K divisible by 256, finite inputs, disjoint buffers and dimensions that fit signed 32-bit indexing. The 8B projections use K of 4,096 or 12,288.

| Buffer | Layout | Minimum base alignment |
|---|---|---|
| Weights | Row-major signed low-nibble-first codes, eight per 32-bit word | 4 bytes |
| Scales | One binary16 gain per 32 consecutive weights | 2 bytes |
| Activations | B rows of K binary16 values, eight per vector | 16 bytes |
| Output | B rows of M values, binary32 for a nonzero final flag and binary16 otherwise | 4 or 2 bytes respectively |

The external activation pointer retains the original `uint2*` declaration for compatibility. The caller must meet the stricter 16-byte alignment before selecting this kernel.

## Arithmetic and load order

Lane L starts at column `8*L` and advances by 256 scalar columns. Each iteration reads one 32-bit weight word and one 128-bit activation vector per position. Four adjacent lanes share the gain at `(row * (K/8) + vector_column) / 4` using integer division. These wider source reads preserve the number of input bytes. Actual instruction counts and memory traffic depend on compilation and caching.

The decoder pairs nibble i with nibble i+4. Masking the two nibbles and XORing each half with `0x6408` creates a half value equal to `1024 + (code XOR 8)`. The binary16 spacing is exactly one in this range. Subtracting 1032 in both halves therefore yields the exact signed integer, including the reserved code for -8. Each weight is converted to binary32 before multiplication.

For each position the kernel keeps the first four products and the next four products in separate dot expressions, adds the two results, then applies the gain in the same accumulator update as the baseline. The XOR shuffle order stays 16, 8, 4, 2, 1. The K loop has unroll factor one to limit live values. Independent positions are unrolled, with one running sum per position. Register allocation and spills still need measurement on the target GPU.

## Verification boundary

Run `python -B -S -m unittest -v test_project23` from the source root. The [CPU tests](../test_project23.py) cover all 1,024 nibble pair and shift combinations, lane and scale indexing, entry point declarations and independent reference versus vector indexing on deterministic inputs at both 8B K dimensions. The two CPU simulations compare packed binary32 output bits. They do not execute CUDA or establish a speedup.

The device [probe](../probe_project23.py) compares both output formats to the W4 baseline at each width. It uses four matrix shapes, including all 8B hidden and feed-forward dimensions. The aligned launch uses 256 threads except for eight positions with more than 4,096 output rows, where it uses 128. These choices came from a preliminary FP32 sweep on synthetic values.

For each of 24 comparisons the probe fills the destination with invalid values, runs each kernel, checks finiteness and compares SHA-256 digests of the full result buffers. Synthetic inputs also cover the signed code -8, which the model quantizer reserves. Each timing follows ten warmup calls. Eight alternating rounds contain 40 calls per kernel. CUDA events measure one kernel at a time with reused inputs. Cache residency may differ considerably from a full-model pass. The [saved times](../results/project23.json) describe a microbenchmark. Use the [campaign](EXPERIMENT23.md) for whole requests.
