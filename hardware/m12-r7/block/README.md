# Block execution and verification

[Controller](m12_block.sv) · [Single-frame bench](tb.sv) · [Paired bench](pair_tb.sv) · [Integer reference](../model/README.md)

## Interface contract

Use synchronous reset between jobs. Keep `compact`, `overlap`, `stream_down` and `paired` stable until reset. Transfer on rising edges with valid and ready asserted. A blocked producer must hold the word and end marker. The sender marks the final word of each input frame. In paired mode, the second frame has its own end marker. Each result contains 64 little-endian 32-bit words. Its last word asserts `out_last`.

Send row-major X (8 × 32 signed bytes), then Wq, Wk, Wv, Wo, W1 and W2. Each output row holds its input coefficients. Signed four-bit packing places the earlier coefficient in the low nibble. The encoder rejects values outside [−8, 7] rather than clipping. Four-bit and eight-bit weights expand to the same signed bytes in the register model.

For `stream_down` the W2 loop order is input pair j, output channel d, pair member k. It emits `W2[64*d + 2*j + k]` with j and d from 0 to 31 and k from 0 to 1. This makes the next 64 expanded bytes sufficient for another reduction step. A controller threshold counts only committed data. For other phases the entire needed projection must have arrived. See [the executable schedule](audit.py).

## Cold timing

From the first accepted word through the last accepted output, inclusive. Host generation, reset, packing, real memory delays and post-run checks are outside the counter.

| Profile | Words in | Last commit | Waiting | Phase enabled | Output | Total clocks |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| burst8 | 2,112 | 2,113 | 2,113 | 658 | 64 | 2,835 |
| overlap8 | 2,112 | 2,113 | 1,591 | 658 | 64 | 2,313 |
| stream8 | 2,112 | 2,113 | 1,517 | 604 | 64 | 2,185 |
| burst4 | 1,088 | 1,089 | 1,089 | 658 | 64 | 1,811 |
| overlap4 | 1,088 | 1,089 | 567 | 658 | 64 | 1,289 |
| stream4 | 1,088 | 1,089 | 469 | 628 | 64 | 1,161 |
| stalled4 | 1,088 | 1,270 | 658 | 620 | 106 | 1,384 |

Only waiting, enabled phases and output time add to the total. An enabled phase may wait on the array's internal dependency. A blocked phase can overlap the same dependency when the next W2 pair is still in transit. That changes the enabled count without changing the 136 accepted DOT2 beats per core. The fastest schedule coincides with 620 writes during enabled phases. The separate `paced8` control offers one word every five clocks and takes 11,279 cycles on R7.

## Paired operation

The [seven tests](reuse.py) run compact striped mode. Append 64 input words for B after the initial frame. B can arrive while A drains. B starts after all its words commit and the consumer accepts all of A. With continuous traffic A finishes at clock 1,161 and B at 1,883. The two cold controls use identical weights, differing only in X. The recovery test resets after an error and loads different weights.

**Commit results only on `done` without `fault`.** On an early or missing input terminator, discard all provisional output and reset. In the truncated test B flags its 15th word as final. Fourteen words reached the staging bank. Seven provisional words of A had left the port when the fault asserted at clock 1,104. No completed output is credited. There is no rollback on the external bus.

## Independent read-side study

[Bank replay](banks.py) reconstructs all nine reductions from model tensors for three seeds. Each operand has its own set of 32 banks. A bank supplies one 16-bit pair per round. Requests for the same address share one read. For a row r, pair column j and width w in pairs, linear placement uses the bank `(r*w+j) % 32`. Skewed placement uses `(r+j) % 32` with local offset `(r//32)*w+j`. The value tensor is pre-transposed for context, and keys and queries use separate rows per token and head. Each layout is checked for aliases and reconstructed numerical results.

The maximum number of distinct addresses in any bank sets the rounds for a beat. Summing that maximum gives **2,592 linear rounds or 136 skewed rounds**. The beat-level address sets require 11,264 source bytes compared with 139,264 bytes delivered to the lanes. These are isolated read counts with ideal broadcast. They exclude write ports, interconnect, transposition, nonlinear units and arbitration. The timed RTL still uses behavioral register arrays.

## Evidence files

Run `python -B -S block/audit.py --full` and `python -B -S block/reuse.py --rtl` from the R7 root. The bench reads no expected numerical answers. The scripts check clock totals, phase durations, output data and raw intermediate tensors before retaining compact [single](results.json) and [paired](pairs.json) records. Use `--capture` only to replace these records after intentional changes. Run `python -B -S block/banks.py` to recompute [the read-side comparison](banks.json).
