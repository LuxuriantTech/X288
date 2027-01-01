# Selecting an attention layout for independent requests

Each request starts at position zero. The decoder uses Qwen3-8B with four query heads per key/value group, eight groups and 128 components per head. The existing nova policy supplies proposed tokens. The model still verifies each proposal before it can enter the answer. The scalar path is the reference.

## One cache write per layer

For verification widths of 2, 4 and 8, the earlier implementation copies the planar keys and values into pairs, then packs the pairs into a pitched cache. The [new kernel](decode25.cu) reads the planes directly. Each 256-thread block handles one proposed token. Eight warps cover its eight groups. A row keeps 256 bytes of FP16 keys, 128 bytes of quantized values and eight bytes for three FP16 scales plus a reserved zero. The cache holds the scale records after each tile of 16 rows.

At graph creation the [adapter](decode25.py) checks that the original operations appear in the expected order, checks the destination and cache geometry and requires 36 replacements per captured width. A width of one keeps the ordinary path. Neither execution uses an earlier request's cache entries.

## Reordering the query work

The reference grid traverses the query heads at one position before advancing to the next position. Two additional layouts place successive query positions from the same key/value group together. They process two or four heads per warp. The four-head layout can reuse more loads within a warp at the cost of more registers. Each query keeps the same causal limit, split boundaries and element order within each split.

| Formatted input IDs | Splits | Verification widths |
| ---: | ---: | --- |
| 1,024 | 64 | 2, 4, 8 |
| 2,048 | 128 | 2, 4, 8 |
| 4,096 | 128 | 2, 4, 8 |
| 8,192 | 128 | 2, 4, 8 |

## Calibration before the campaign

The runner generates synthetic finite keys, queries, values and valid scales with NumPy seed 250241. No evaluation answers or model weights enter the choice. For every row and width, the test compares the full cache after the two append paths, then compares partial attention numerators and normalization records for the three layouts. A difference stops calibration. The raw record retains SHA-256 digests.

After warmup, each permutation of the three layouts runs once. Each event interval measures 16 launches of a single layout. The six resulting per-launch times supply each median. A grouped layout must beat the reference median by **more than 2%** to be selected. Ties with the reference keep the reference. The selector uses only the length and verification width. It never uses the contents of a request. Uncalibrated lengths use the reference layout.

The inference record includes [the calibration](results/inference.json) under `decode`. The [offline audit](audit250.py) recomputes all 12 choices and checks the source digest. The kernel comparison excludes cache appends, the rest of the model, graph construction and the host loop. Only the paired request windows support end-to-end comparisons. A layout chosen on this board may perform differently elsewhere. Recalibrate on the target machine with the [reproduction guide](REPRODUCE.md).
