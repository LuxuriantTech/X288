# A network larger than the SRAM

The 64–1,024–10 classifier uses **76,810 parameters**. Its 1,024 hidden units are a fixed random projection with ReLU. The CPU fits the 10,250 output weights and biases by ridge regression. At a 32-bit word per parameter, the network occupies 307,240 bytes, nearly 19 times the 16 KiB data store. R5 evaluates the network in 32 tiles without moving intermediate activations or scores to the host.

[Open the offline explorer](../Explore-M12-R5.html) to follow the ten running scores for each of the 15 RTL inputs. Its slider reads the tile stores in the four traces. The final choice uses all 1,024 units.

## Two distinct evaluations

| Evaluation | Inputs | Correct | Evidence |
| --- | ---: | ---: | --- |
| Eight-core RTL, each of four schedules | First 15 test rows | 14 | All 20,160 stores and 150 final scores checked per schedule |
| CPU, quantized inference | All 1,797 test rows | 1,758 | NumPy vectorized replay and separate scalar program agree on all 17,970 scores |

The first 15 images are in file order. They are part of the full test split, and their class counts are unequal. The sixth row, a five, is read as nine. The CPU result of 97.83% describes a larger sample and must be kept separate from RTL coverage. The inputs come from [UCI Optdigits](../inference/README.md). [Attribution and licensing](../NOTICE) apply to the dataset and its adaptations.

## Driver and memory map

Each [driver](tb_stream.sv) run resets once. It writes fifteen input vectors, the ten initial score biases for each image, and one tile of the two weight matrices. The single host port is the only path into SRAM. A tile has 480 hidden descriptors with ReLU and 150 descriptors that add a partial sum to each saved output. A barrier separates them. The dispatcher must drain before the driver overwrites weights. No precomputed hidden values, reference outputs or classification labels enter the simulation.

| Words, inclusive | Count | Contents | Lifetime |
| --- | ---: | --- | --- |
| 0–974 | 975 | 15 rows of 64 centered pixels and a constant one | All tiles |
| 976–3,055 | 2,080 | 32 hidden rows of 65 weights | One tile |
| 3,056–3,535 | 480 | Hidden activations | One tile |
| 3,536–3,855 | 320 | 10 output rows of 32 weights | One tile |
| 3,856–4,005 | 150 | FP32 scores seeded with output biases | All tiles |

The remaining 91 words are unused. The host writes 77,925 words and reads 150 final words. The 1,152,000 BF16 products, ReLU and running FP32 sums all execute in RTL. Host software selects the winning score only after readback.

| Bank selection | Host protocol | Execution | Transfers | Total cycles |
| --- | --- | ---: | ---: | ---: |
| Low bits | Separate request and response | 562,048 | 156,150 | 718,198 |
| Low bits | Pipelined | 562,048 | 78,108 | 640,156 |
| XOR | Separate request and response | 541,632 | 156,150 | 697,782 |
| XOR | Pipelined | 541,632 | 78,108 | 619,740 |

With one outstanding transfer, the next request can share the previous response edge. Each burst of N words therefore takes N + 1 cycles. There are 32 write bursts and one read burst, for 78,075 + 33 clocks. Pipelining saves 78,042 cycles with either bank map. Changing only the bank map saves another 20,416 cycles for this command order. Combining the two changes saves 13.71% versus the low-bit single-transfer case. Only the low-bit configuration has a physical implementation in this release.

The counter starts after reset and includes command submission, barriers, the SRAM transactions and host readout. The testbench supplies weights on demand, with no external DRAM, bus traffic, DMA stalls or software latency. These are elapsed simulation clocks, with no claim about end-to-end inference time on a board.

## Fitting and numeric checks

[fit.py](fit.py) forms the first layer from 64 signed unit weights and one integer bias per hidden unit, using Python Random with seed 5288. A pixel value is shifted by four. Hidden sums are exact small integers. The fitting script applies ReLU and rounds the features to BF16. It centers the feature and one-hot target matrices over 3,823 training rows and solves the normal equations with a diagonal penalty of 10,000. The intercept accounts for the two means. Neither the output fit nor the projection uses test labels.

The output coefficients and intercepts share a factor of 2²⁰ and round to whole numbers. At inference each product rounds its operands to BF16, with ties to even. Fused sums round once to FP32 per term. The host seeds each accumulator with the FP32 intercept and does not round the saved sum between tiles. [score.py](score.py) recomputes the hidden dot product by subtracting twice the sum over negative positions from the row sum. It compares a digest of all CPU score words, serialized as little-endian FP32, to the independent vector implementation.

## Reproduction from the R5 directory

```sh
python -B -S stream/run.py
python -B -S stream/test_stream.py
python -B -S stream/score.py
python -B stream/fit.py
python -B -S stream/run.py --full
```

The first three commands use the standard library only. The fourth needs NumPy and refits the classifier. The last requires Icarus and runs the four continuous RTL simulations. Negative controls change a write, a transfer count, an elapsed cycle and a readback. The checker rejects each modified trace.

The trace tags are `W` (tile-relative cycle, core, address and value), `T` (tile number, preload words, execution cycles and cumulative cycles), `H` (address and host readback) and `Z` (total elapsed cycles). [results.json](results.json) retains all 32 tile times for each run. Each compressed trace uses the name of the bank map, with `_burst` denoting the pipelined host.
