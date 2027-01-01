# Loading the Transformer block

The R7 loader writes 2,112 consecutive 32-bit words in **2,113 cycles** with an always-ready consumer. The R6 single-island host interface takes **10,560 cycles** to write the same values. Packing the fixture's weights in signed four-bit fields brings the R7 transfer to **1,089 cycles**. These measurements cover input delivery only.

## What the simulation measures

| Weight format | Frame bytes | Words written | R6 write cycles | R6 verification reads | R6 read cycles | R7 write cycles | R7 with stalls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Eight bits | 8,448 | 2,112 | 10,560 | 2,112 | 10,560 | 2,113 | 3,664 |
| Four bits | 4,352 | 1,088 | 5,440 | 1,088 | 5,440 | 1,089 | 1,893 |

[The R6 bench](tb_reference.sv) drives a complete R6 fabric with one eight-core island and functional IHP SRAM models. Each address uses a separate request and acknowledged response. Each operation took five clocks with no other traffic. Every value is read back and checked in a separate pass. R6 treats packed data as opaque words. This exercise establishes storage and transport costs only.

[The R7 bench](tb_loader.sv) monitors the scratchpad write port directly. There are zero read transactions. It checks every write address and value, including stability throughout backpressure. In both paths the data portion of a write is 32 bits. R6 also carries explicit addressing, routing, operation and response signals. R7 infers addresses, has one destination and has no individual acknowledgments. Its consumer is a ready/valid sink. The comparison includes these differences in service and storage interfaces.

Counting begins at the first offered word and ends at the rising edge that consumes the final R6 response or commits the final R7 write, inclusive. Reset, terminal checks and R6 verification reads are excluded from write time. Continuous R7 traffic reaches one write per clock after filling the slot. The frame averages are 0.9995 and 0.9991 words per clock. At equal encoding the cycle ratios are 4.998 and 4.995. Comparing R6 eight-bit traffic with R7 four-bit traffic yields 9.697, combining a protocol change with 48.48% fewer bytes. These ratios do not include packing, compute, overlap, off-chip bandwidth, physical timing or energy.

## Frame and handshake

The seed-288 fixture in [the integer reference](../model/block.py) supplies 256 signed activation bytes followed by 8,192 weights in row-major order across `wq`, `wk`, `wv`, `wo`, `w1` and `w2`. Address zero holds the first four activation bytes, least significant byte first. Weights start at address 64. Each weight occupies a byte or a two's-complement nibble, least significant field first. The packed form is lossless for this fixture's range of −4 through 4. The audit checks the unpacked sequence before generating either RTL fixture.

[m12_loader.sv](m12_loader.sv) accepts one frame per active-high synchronous reset. Set `WORDS` to 2,112 (default) or 1,088. An input transfers when `in_valid && in_ready` at a rising edge. Hold data and `in_last` through acceptance. The one-word slot can drain and refill on the same edge. An output commits when `wr_valid && wr_ready`. The loader refuses further data while the final word is pending and raises sticky `done` only after that write commits.

Assert `in_last` exactly on the final accepted word. An early or missing marker consumes the offending input, suppresses its write and raises sticky `fault`. Previously committed writes remain in memory. Reset discards pending data, clears both flags and restarts the address at zero. A sender that pauses indefinitely before the last word leaves the receiver waiting. There is no timeout or data-integrity code.

## Reproduction

From the R7 directory, run the following with standard Python and, for replay, Icarus Verilog and vvp.

```sh
python3 -B -S transfer/audit.py
python3 -B -S transfer/audit.py --rtl
```

The default audit rebuilds the frames, hashes the transmitted bytes and compares [the saved results](results.json) with expected counts. The clean model is five clocks per R6 transaction and one fill clock plus one clock per R7 word. A Python queue predicts the stalled case. The live option reruns both benches in both formats and compares their measured records with the same expectations and the saved evidence. Use `--capture` only to replace the saved records after replay.

Each format exercises uninterrupted flow, deterministic source bubbles and sink stalls, early termination at words 1 and 64, a missing final marker, and reset while a middle or final write is blocked. The stall case holds the last write for at least nine clocks. Successful and failed terminal states reject extra traffic for eight probe clocks. In the clean trace, the single blocked input is an intentional extra offer during final drain. Fault traces include the rejected word in the accepted-input count. Reset traces end before the reset edge.

The [reference subset](reference/) preserves R6 fabric and R5 dispatcher, cluster, quad and SRAM sources. The two unchanged R5 core files are shared with [the array](../array/r5/). The [R5 notice](reference/r5/NOTICE), [license](reference/r5/LICENSE), [IHP license](reference/r5/memory/models/LICENSE) and [IHP provenance](reference/r5/memory/models/provenance.json) accompany the subset. Other assets mentioned in the original R5 notice belong to that earlier release.
