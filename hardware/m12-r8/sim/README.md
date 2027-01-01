# R8 transaction replay

[Simulation bench](tb.sv) · [Checker](run.py) · [Metrics](results.json) · [Eight engines](eight.txt.gz) · [One engine](one.txt.gz)

## Frame contract

Reset synchronously before each job. Keep `overlap` stable. Hold valid, data and the end marker until ready is high on a rising edge. Transmit exactly 1,088 little-endian 32-bit words. Mark the final word with `in_last`. Mixing frames is unsupported. Each success returns 64 output words. The counter starts at the first offered and accepted word, includes the last accepted output and excludes reset and host preparation.

1. X contains 8 × 32 signed bytes, organized as 32 groups of eight. For each of four pair positions, send the corresponding pair from all 32 groups in ascending bank order. One input word contains two consecutive groups. Output uses the same permutation.
2. Weights arrive as Wq, Wk, Wv, Wo, W1 and W2. Split the 64 W1 output rows into two sets of 32. For each set, loop over column pairs and then output rows. Each byte holds the even coefficient in the low nibble and the odd coefficient in the high nibble. A word targets four successive banks. Each coefficient must fit [−8, 7].
3. A one-word scatter register retains its data until all addressed banks have granted the write. A complete group can retire on the same edge that accepts its successor. The controller reads a weight row only after all eight input words for that row commit. A malformed end marker raises a sticky fault. Apply reset and resend the entire input.
4. Results become valid only after the final residual has been written to SRAM. The host restores output order from pair position, word offset and half-word. See `verify` in [run.py](run.py) for exact indexing.

The [R7 integer reference](../reference/block.py) generates the three main fixtures. Input seeds are 288, 1207 and 4711. The core definitions and [array](../reference/m12_array.sv) are unchanged from [R7](https://github.com/LuxuriantTech/X288/tree/m12-r7/hardware/m12-r7). Inputs and weights are the only numerical stimulus. Testbench clocks are digital timing references.

## Memory map and contention

Bank b is usually 4 × token + head. It holds a pair at each nine-bit row address. A score uses two 16-bit fields. Other tensor pairs occupy the low 16 bits. V is transposed directly at writeback. Its bank selects the channel and its pair selects two adjacent tokens. The upper half of the 32-bit word is otherwise zero.

| Rows | Stored values |
| --- | --- |
| 0–3 | X |
| 4–19 | N1, Q, K, transposed V |
| 20–31 | Scores, probabilities, context |
| 32–43 | Output projection, first residual, N2 |
| 44–59 | Up projection and ReLU, eight rows each |
| 60–67 | Down projection and final residual |
| 128–255 | Q, K, V, output, two hidden weight groups and down weights |

Each bank has its own pointer. A is the activation and writeback client, B the second operand, D the loader. On a contested edge the winner is the first active requester in the cyclic order starting at the pointer. The pointer advances past the winner. A client retains its address and request until granted. Response ownership follows the grant by one clock. Writes acknowledge with zero. The [bank bench](../memory/README.md) also tests fixed priority as a negative control.

## Trace and audit

Each ASCII trace is gzip-compressed. `BEGIN` and `END` delimit jobs. `PH` marks a phase and its first clock. `BUS` records each active service clock. The fields are clock, A write flag, row addresses A/B/D, request masks A/B/D and grant masks A/B/D. Masks are hexadecimal with bank zero in the low bit. `D` and `W` give the bank and data for every loader and result write. `R` gives the bank and returned value for each read. `OUT` records accepted output words. `END` carries elapsed clocks, input and output words, accepted DOT2 beats per core, blocked output clocks and the fault flag.

The RTL bench checks grant exclusivity, next-cycle response ownership, all-core issue masks and output stability. The independent Python checker reconstructs arbitration including retained requests, validates every written address against the tensor image and tracks each read against earlier commits. It rejects six deliberately corrupted event types and checks the constant division multipliers over their entire required domain. Recorded hashes cover the RTL and the normalized event sequence.

There are 11 jobs with eight engines and two one-engine controls. The 12 successful jobs each grant 6,272 writes and 6,912 reads, including 2,048 tensor writes with 4,096 intermediate and final values. The thirteenth job ends early at input word 631. It produces no accepted output and requires a reset. Its earlier writes are left in memory. All operands needed after reset must be freshly committed.

Run `python -B -S sim/run.py --full` from the R8 directory. Use `--capture` only to rebuild both compressed traces and the result summary after an intentional design change. The GDS and timing files do not take part in the cycle count.
