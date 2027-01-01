# Cross-checking the projection simulator against RTL

The CUDA model gives a memory-service estimate for a particular schedule. This test answers two separate questions. Can the RTL compute the same partial sums? Does the predicted sensitivity to bank selection survive real pipeline and host traffic?

## Test vectors

For each of the three workloads in [the simulator](../sim/README.md), regenerate the first eight output rows with the same deterministic byte stream. Stop after tile two. A DOT2 tile reads 64 scalar pairs per row. A BF16 tile reads 32. The first descriptor starts at zero and the second reloads its predecessor's 32-bit result. The testbench writes the operands over the normal host bus, issues eight descriptors through stream 1, fences the island, and compares every word read over the host interface against independently accumulated scalar products. All chosen BF16 values and partial sums are exact in their respective formats.

Each of the 12 jobs per bank selection uses two tiles. The first four jobs use 1,024 × 1,024 DOT2. The next four use 1,024 × 3,072 BF16, then 896 × 896 DOT2. Within each set, the order is private pitch 1, private pitch 8, shared pitch 1, shared pitch 8. Pitch is the word distance between consecutive lanes. Tests run on a single complete eight-core island, including the dispatcher and IHP functional models. Changing `.XOR_BANK(0)` to `.XOR_BANK(1)` in a temporary copy is the only difference in the exploratory variant.

## An optimization with no RTL change

The input vector is common to all eight rows. For each of the 32 terms, write one copy of the input and eight weights. Point all eight A operands to that input address. Keep the weight addresses and output slots distinct. This removes 224 of 512 writes and preserves the resident execution interval in this test. Each host write or read costs five cycles here. Never alias different input vectors or overlap a live result.

| Two tiles on one island | Host writes, cycles | Submission to fence | Readback | Total cycles |
| --- | ---: | ---: | ---: | ---: |
| Private, pitch 8, low bits | 5,120 | 1,082 | 80 | 6,282 |
| Private, pitch 1, low bits | 5,120 | 714 | 80 | 5,914 |
| Private, pitch 8, XOR | 5,120 | 714 | 80 | 5,914 |
| Shared, pitch 8, low bits | 2,880 | 1,082 | 80 | 4,042 |
| Shared, pitch 1, low bits | 2,880 | 714 | 80 | 3,674 |
| Shared, pitch 8, XOR | 2,880 | 714 | 80 | 3,674 |

At pitch 1, sharing saves **37.88%** of elapsed cycles. At fixed private pitch 8, the XOR variant saves 34.01% of submission-to-fence time but only 5.86% overall. The deployed low-bit design attains the same best result here by changing layout alone. The 131 versus 1,027 cycles in the simplified simulator cover only the two private tiles' modeled bank service. They exclude the host, descriptor pipeline, arithmetic latency and readback. The schedules are different.

Run `python3 -B -S bridge/audit.py --rtl` with Icarus Verilog and vvp. The default checks the captured file and vector fingerprint. The live replay verifies 384 partial sums across 48 tiles, including repeated configurations. `--capture` replaces the recorded file in a working copy. These are digital simulation cycles, without physical timing, off-chip transfers or concurrent inference and training.
