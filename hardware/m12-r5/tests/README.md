# RTL campaign

The tests use the unmodified IHP functional models in [memory/models](../memory/models/) and the same mixed datapaths for all three resident programs. The [fourth program](../stream/README.md) has its own driver because it replaces weights between stages.

## Resident experiments

| Study | Stimulus | Runs | Per-run evidence |
| --- | --- | ---: | --- |
| [Concurrent training and inference](results.json) | 4 or 8 cores, low or XOR bank map, serial or concurrent | 8 | 7,168 writes and 1,099 final words |
| [Frozen INT8 classifier](../inference/README.md) | 8 cores, low-bit map, one batch at a time | 50 | 360 scores per full batch, 330 for the last |
| [Larger BF16 network](large.json) | 4 or 8 cores, low or XOR bank map | 4 | 13,064 writes and 1,873 final words |

The concurrent case puts the 217-parameter training program in the lower half of memory. A 650-coefficient classifier scores the first 36 test images in the upper half. All cases use eight single-port bank pairs. The four-core control has 16 contexts. The eight-core case has 32. The serial baseline waits for the entire training stream to retire before it submits inference. The concurrent case releases both at once.

| Cores | Address map | Serial cycles | Concurrent cycles | Concurrent training end | Concurrent inference end |
| ---: | --- | ---: | ---: | ---: | ---: |
| 4 | Low bits | 62,398 | 61,110 | 61,110 | 13,181 |
| 8 | Low bits | 40,591 | 39,592 | 39,592 | 7,824 |
| 4 | XOR | 61,132 | 59,990 | 59,990 | 13,178 |
| 8 | XOR | 39,069 | 38,449 | 38,449 | 7,888 |

For the low-bit case, eight cores reduce resident pair time by 35.21% versus four. The reciprocal rate rises by 54.35% at a common clock. At eight cores, concurrency saves 999 cycles compared with running the programs in sequence. Training takes 4,680 cycles longer. None of these figures measures power or end-to-end software performance. The four-core control is an R5 configuration. Comparing its cycle count directly with an R4 workload would change the programs and memory together.

The 50 evaluation batches are consecutive, disjoint slices of the 1,797-row UCI test file. The first 36 images in the concurrent experiment also occur here and count only once in the full-split result. CPU software fits the classifier on the training file. RTL computes all 17,970 scores. The host resolves the winning class. The [explorer](../Explore-M12-R5.html) shows the scores read from SRAM for each example.

## What the simulator sees

[The testbench](tb_run.sv) receives a word image and a sequence of 80-bit commands, stage-end flags and readback addresses. Only the Python reference receives expected values. [campaign.py](campaign.py) flattens stages, checks every command, reconstructs the operand addresses and compares every store. Address, operation, grant and completion checks use simulator taps under `ifndef MAPPED`. The separate mapped test compares the cycle count and final readbacks through the public host interface.

Each gzip file contains an ASCII event stream. Cycles start at zero. Completion counts are elapsed clocks, so an event at cycle zero consumes the first clock. Waiting is summed by port. It can exceed elapsed time.

| Tag | Payload | Meaning |
| --- | --- | --- |
| C | cycle, context, job | Dispatch to an available context |
| A | cycle, context, opcode | Issue to a datapath, including setup |
| R / S | cycle, context, address | Accepted read / stalled request |
| W | cycle, context, address, word | Accepted write |
| D | cycle, context | Successful completion |
| Z | count | Last job drained |
| H | address, word | Post-run readback |

The resident counter includes barriers and contention. It starts after preload and stops before final readout. The [tiled experiment](../stream/README.md) separately counts every host request and response. Its trace format records writes and time boundaries. It does not record every operand read.

## Commands from the R5 root

```sh
python -B -S tests/campaign.py
python -B -S tests/large.py
python -B -S tests/test_campaign.py
python -B -S tests/campaign.py --rtl
python -B -S tests/campaign.py --full
python -B -S tests/large.py --full
```

The first three commands work offline with Python 3.11 or newer. The last three require `iverilog` and `vvp` on PATH. The short regression runs the concurrent low-bit eight-core case, the serial XOR four-core case and the last partial digit batch. Full replay compares live events to every stored trace. Negative tests deliberately change seven event sequences. Use [the root audit](../audit.py) to check all components and archives together.
