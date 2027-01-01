# X288 M12 R7 | One causal Transformer block on 256 simulated cores

[Design review, 14 pages](X288-M12-R7-EN.pdf) · [Offline explorer](Explore-M12-R7.html) · [30 bench cases](X288-M12-R7-cycles.csv) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r7)

The fastest single-input run takes **1,161 simulation clocks** from the first input word through the last output word. The serial eight-bit reference on the same R7 block takes 2,835. The change saves 59.05% of the clocks under the same 32-bit port and ready sink. The inputs have eight embedded tokens each. None of the timing numbers are tokens per second.

![X288 R7 block data paths, staging banks and 256-core array](architecture.svg)

## What ran

[SystemVerilog](block/m12_block.sv) implements one pre-norm forward block with 32 channels, four heads of width eight, causal attention, two residual paths and a 64-channel ReLU hidden layer. Its only numerical inputs are the 256 activation bytes and 8,192 weights. Each of the [256 R5 cores](array/README.md) accepts 136 DOT2 beats for a total of **69,632 signed products** per block. Separate RTL logic computes the other operations. The two hidden halves take distinct array passes.

The original R6 fabric remains the baseline for a [standalone transport test](transfer/README.md). The R7 execution path uses the R5 arithmetic with a new lockstep controller, sequential receiver and behavioral tensor registers. There is no like-for-like R6 full block time.

## Measured effects

| Controlled comparison | From | To | Reduction |
| --- | ---: | ---: | ---: |
| Input bytes, eight-bit to four-bit weights | 8,448 | 4,352 | 48.48% |
| Single block, fixed eight-bit schedule change | 2,835 clocks | 2,185 clocks | 22.93% |
| Single block, fixed four-bit schedule change | 1,811 clocks | 1,161 clocks | 35.89% |
| Single block, packing and scheduling | 2,835 clocks | 1,161 clocks | 59.05% |
| Two distinct inputs, reuse versus two optimized loads | 2,322 clocks | 1,883 clocks | 18.91% |

All three original fixtures produced identical output bytes and identical intermediate tensors across all six schedules. Their weights lie in [−4, 4], so each signed four-bit field preserves the original coefficient. Packing cannot losslessly represent arbitrary eight-bit weights. The compute path continues to operate on signed bytes.

The [reuse test](block/pairs.json) retains one set of weights for exactly two independent inputs. Their attention states remain separate. The second activation bank adds 256 bytes. Delaying the second input raises the pair to 2,038 clocks. Holding the output for two of every six clocks raises it to 1,947.

## Reproduce

From this directory use Python 3.11 or newer. Preserve LF endings on checkout. For live replay put `iverilog` and `vvp` on PATH. The complete single-block and reuse suites agreed on Windows with Icarus Verilog 13 and on Linux with Icarus Verilog 12.

```sh
python -B -S audit.py
python -B -S audit.py --rtl
python -B -S audit.py --full
```

1. The default verifies [the file inventory](SHA256SUMS), rebuilds the software references, checks archived digests and cycle counts, and regenerates the data exports in memory.
2. `--rtl` adds the array, transport, seven selected frames and seven reuse tests. The GitHub workflow runs this subset.
3. `--full` runs all 23 single frames, plus the same array, transport and reuse checks. The checker compares 94,208 intermediate and final values and 5,888 output bytes in the single-frame suite. It also checks negative controls that intentionally corrupt captured data.

See the [execution contract](block/README.md) for wire order, counters, bank model and error handling. Open the downloaded HTML file locally to change seed, head, token and transfer schedule. Rebuild the explorer and CSV with `python -B -S viewer.py` and the report with `python -B report.py` using ReportLab 4.4.10. Make changes in a working copy because regenerated files may differ from the release inventory.

## How to interpret the evidence

- The [integer reference](model/README.md) defines exact stage values. The [binary64 study](quality/README.md) compares 32 synthetic seeds. Output cosine averages 0.999750 with mean absolute error 0.027547. This measures arithmetic agreement on one untrained block.
- The [banked read replay](block/banks.py) exercises two layouts across the nine reductions. It assumes independent read banks and ideal broadcast. It is separate from the timed RTL.
- The design has no integrated physical SRAM, HBM, interposer, verified clock rate or energy model. The report makes no silicon, training, long-context, MLPerf or NVIDIA system claim. For earlier, separate host-GPU experiments see [R6](https://github.com/LuxuriantTech/X288/releases/tag/m12-r6).

Original software and RTL use [Apache-2.0](LICENSE). See [NOTICE](NOTICE) for IBM Plex and the IHP SRAM models used in the transport comparison.
