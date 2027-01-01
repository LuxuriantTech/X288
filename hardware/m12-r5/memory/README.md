# Eight-bank shared SRAM

The controller stores 4,096 words of 32 data bits and eight parity bits each.
Eight 512 × 32 macros provide 16 KiB of payload. Eight 512 × 8 macros add
4 KiB of parity, for 163,840 stored bits in total. Each bank operates its
two single-port macros in lockstep. With nine clients, eight simultaneous
grants move up to 32 bytes of payload per cycle across reads and writes
combined. Five clients can use at most five banks per cycle.

## Addressing and transaction order

In [m12_sram.v](m12_sram.v), client 0 occupies the least significant slice
of each bus. The 12-bit address counts words. The row is always bits 11
through 3. The default mapping uses the three low bits for the bank.
With `XOR_BANK=1`, the bank is `addr[2:0] ^ addr[5:3]`. Each row therefore
uses every physical bank once. Addresses 0, 8, 16, …, 56 collide in the
default mapping and spread across eight banks with XOR. Addresses 0, 9,
18, …, 63 do the reverse.

A requester holds its offer stable until the rising edge with both
`req_valid` and `req_ready` asserted. An accepted write commits on that
edge and returns a zero acknowledgement. A read returns the data from
the latest accepted write to the same word. The reply is valid during
the cycle immediately following acceptance. The client can consume that
reply and issue another request on the same edge. If it stalls, its
response remains stable while another client can access the same bank.
Reset suppresses grants and valid replies. A rising edge under reset
flushes pending replies and resets priority. Committed storage survives
reset. Unwritten words have unspecified contents.

Each bank starts at port 0 and resumes its cyclic priority scan after its
last winner, including across idle cycles. Every competing grant reduces
the distance to a continuously eligible client in that scan. The bound
is eight bypasses for nine clients and four for five clients, excluding
reset and time blocked by an outstanding reply. The Python audit checks
this property for 20,736 and 400 combinations of starting position,
target and eligible set respectively. This is a check of the abstract
policy. The implementation is exercised by simulation.

## Error behavior

Parity bit `k` is the XOR of bits `4*k` through `4*k+3`. On reads the
controller ORs the eight mismatch flags into `rsp_error` and reports the
raw word. There is no correction or automatic repair. An even number of
flips in every group of four data bits and its parity bit can escape
detection.

Every configuration injects 344 faults directly into the IHP simulation
arrays. Each bank receives one test at every data and parity bit position
and one two-bit data error spanning two nibbles. All 328 of those cases
raise an error. The remaining 16 cases deliberately demonstrate missed
errors, one same-nibble pair and one matching data/parity pair per bank.
The test rewrites and rereads each affected word. The position sweep
samples different rows and does not inject a fault into every cell.

## Reproduction

Run these commands from the release root with Python 3.9 or later.
The second command also requires `iverilog` and `vvp` on PATH. The runs
use temporary files and need no network access.

```sh
python3 -B -S memory/audit.py
python3 -B -S memory/audit.py --rtl
```

The first command verifies the recorded source and vendor file hashes,
checks fairness and regenerates the four traces from [oracle.py](oracle.py).
The oracle uses logical word storage and cyclic distance to select winners.
The second command also replays the traces through [tb.sv](tb.sv) and the
IHP models with `-g2012 -DFUNCTIONAL`. It checks grants, physical enables,
row addresses, parity writes, reply validity and every valid payload
before and after each rising edge. Each configuration writes and reads
all 4,096 addresses, contends on every bank and exercises stalled replies,
reset, fault injection and 1,200 cycles of seeded mixed traffic. Changing
grants changes later traffic. The counts measure coverage and do not
rank mapping performance.

| Ports | Mapping | Cycles | Reads | Writes | Replies retired | Flushed | Eight grants |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 5 | Low | 4,521 | 6,347 | 5,790 | 12,100 | 37 | 0 |
| 5 | XOR | 4,522 | 6,376 | 5,720 | 12,058 | 38 | 0 |
| 9 | Low | 3,626 | 7,392 | 6,630 | 13,968 | 54 | 1,024 |
| 9 | XOR | 3,628 | 7,324 | 6,648 | 13,914 | 58 | 1,024 |

Four temporary changes to the nine-port XOR design must fail at the
recorded cycle. Disabling XOR changes the parity written to a physical
bank at cycle 2. Fixed priority changes the grant at 1,028. Ignoring
parity changes a reply at 1,355. Discarding a stalled payload changes
the reply at 1,356. These zero-based checks passed with Icarus 12 and 13.
[results.json](results.json) records the trace hashes and detailed counts.

## IHP model provenance and scope

The two macro wrappers and their shared single-port behavioral core are
unmodified files from [IHP-Open-PDK at e73adb4](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13g2/libs.ref/sg13g2_sram/verilog).
Copyright 2023 IHP PDK Authors. The upstream [Apache 2.0 license](models/LICENSE)
and original file notices are included. [provenance.json](models/provenance.json)
records each upstream path, revision, byte count, SHA-256 and Git blob ID.
The downloaded bytes matched the repository blob IDs at that revision.

For functional simulation include `models/*.v` and define `FUNCTIONAL`.
For synthesis use the macro library definitions alongside the controller.
The two physical instances in each bank are `banks[b].u_data` and
`banks[b].u_parity`. Both have full write masks, disabled BIST and
`A_DLY` tied high. There is no inferred-array alternative in the controller.
Functional simulation does not check setup or hold margins, routing,
power integrity, silicon reliability or maximum clock frequency.
