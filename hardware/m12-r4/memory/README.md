# Shared SRAM

Four cores and the host share 4,096 words. The array holds 16 KiB of payload
and 512 bytes of parity, for 135,168 stored bits. The maximum is four word
transfers per cycle when the requests select distinct banks. Reads and writes
share this limit. No clock rate is assumed.

## Addressing and ordering

For word address `a`, the row is `a >> 2` in both mappings. The default bank
is `a & 3`. With `XOR_BANK=1` the bank is `(a ^ (a >> 2)) & 3`. Each mapping
is a permutation of the four columns within every row. Words 0, 4, 8 and 12
collide by default and occupy four different banks with XOR. Words 0, 5, 10
and 15 do the reverse. The workload determines which mapping helps.

The rising edge that accepts a request defines the memory order. A store
commits on that edge. Its acknowledgement contains zero data and no error.
A read observes the latest previously accepted store to the word. Contending
reads and writes to one word are serialized, including requests from the host.
There is no atomic read-modify-write operation across requests.

Each reply becomes valid in the cycle following acceptance. A port can accept
another request on the edge that consumes its reply. If the consumer stalls,
the port saves the data and error locally while the bank serves other clients.
Reset drops pending replies and requests and restores initial grant priority.
It preserves committed stores. Unwritten addresses have unspecified contents.

Each bank starts at port 0. After serving port `p`, it starts at `(p+1) % 5`
and skips ineligible clients. A continuously requesting client with space for
its reply can be bypassed at most four times before acceptance. Each competing
grant strictly reduces the cyclic distance from the scan start to that client.
The bound excludes reset and time waiting for the client's previous reply to
be consumed. The audit checks all 400 combinations of starting position,
target and competing subset in this abstract policy. The RTL checks use
simulation. They do not constitute an exhaustive hardware proof.

## Recorded checks

| Mapping | Cycles | Accepted | Retired | Flushed on reset | Four grants in a cycle |
| --- | ---: | ---: | ---: | ---: | ---: |
| Low bits | 12,408 | 33,664 | 33,614 | 50 | 3,682 cycles |
| XOR | 12,407 | 33,653 | 33,607 | 46 | 3,643 cycles |

The flat Python memory in [oracle.py](oracle.py) holds logical words. It
selects winners by cyclic distance independently of the RTL priority masks.
[tb.sv](tb.sv) compares grants, reply validity and every valid payload against
the resulting trace on each cycle, including stalls. The two traces use the
same seed. A blocked request keeps its payload, so subsequent traffic depends
on the grants. These counts measure test coverage and cannot rank the mappings.

Each trace includes the following checks.

* Each of five clients gets 40 grants in a 200-cycle collision on one word,
  repeated on all four banks with interleaved stores and reads.
* While the host holds a read reply, another port writes the same word and
  performs 256 consecutive reads. A reset also discards a pending store
  acknowledgement while preserving the committed value.
* A full write sweep and two read sweeps cover every address, with 8,192
  randomized cycles of traffic, backpressure and resets between read sweeps.
* Direct memory injection flips the parity bit, one data bit and two data
  bits separately in every bank. Eight single-bit corruptions raise errors.
  The four double-bit corruptions pass silently, as expected for even parity.
  Reads return the stored data even on error. A store repairs the word while
  the old read reply is stalled. Request wires and reply registers have no
  separate error protection.

Across the two mappings, nine RTL mutations must fail at the recorded first
divergence and with the expected mismatch type. Compilation failures cannot
count as detections.

[results.json](results.json) includes the traces' SHA-256 digests, counts
per port, wait histograms for accepted requests (bins 0 through 4), tool
versions and negative controls. Contention counts are per bank and cycle.

## Replay from the R4 directory

```text
python -B -S memory/audit.py
python -B -S memory/audit.py --rtl
python -B -S memory/audit.py --synth
```

The first command needs only Python 3.10+ and checks archived evidence against
regenerated vectors and source digests. The second runs Icarus Verilog and
the mutations. The third uses Yosys or YoWASP Yosys. The flags can be combined.
Adding `--record` to a combined replay replaces the evidence after both checks
succeed. Temporary vectors and tool files stay outside the release.

For both configurations, Yosys 0.72 produced four `$mem_v2` cells after
`proc; opt -full; memory -nomap; opt -full; check -assert`. Each cell has
1,024 rows of 33 bits. Yosys represents one physical access using a synchronous
read channel and a synchronous write channel. The audit checks that their
addresses and clocks match, all write bits share one enable and the read
enable is gated by the inverse of that write enable. A different optimizer
may change the gate structure and require a fresh inspection. This check
establishes single-access semantics at the generic memory level. Macro
selection, packing, physical area, timing and power remain open.
