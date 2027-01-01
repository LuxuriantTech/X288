# R5 compute and dispatch

[m12_dispatch.v](m12_dispatch.v) accepts two independent 80-bit descriptor
streams. With the default `CORES=8`, [m12_cluster.v](m12_cluster.v) contains
eight mixed-precision pipelines and 32 resident descriptor contexts. Each
group of four contexts shares one pipeline and one SRAM request port.
At most two new descriptors can issue from the dispatcher per clock.
The 32 contexts provide concurrency for latency hiding. Peak compute issue
is bounded by the eight pipelines.

Set `CORES=4` on the same top for a 16-context control. Both configurations
use the same eight-bank [memory](../memory/m12_sram.v) with one additional
host port at index `CORES`. The top passes `XOR_BANK` through the cluster.
The default is 0 for linear banking. Set it to 1 for XOR banking.
Use named parameters on both modules.

The [quad](m12_quad.v), [core](m12_core.v) and [BF16 MAC](m12_bf16_mac.v)
sources are byte-identical to their R4 versions. The four context IDs on
core c correspond to cluster lanes 4c through 4c+3. The 80-bit descriptor
has A, B, D and G in consecutive 12-bit fields from the least significant
bit, followed by four bytes for term count, A stride, B stride and flags.
Flag bits 0 through 4 enable DOT2, seed from D, negate A, ReLU and gate
respectively. DOT2 permits only the seed option. Reserved flags must be
zero. Addresses and strides count 32-bit words. Supported term counts are
1 through 255. Internal completion codes are 0 for success, 1 for an
invalid descriptor, 2 for a numeric error and 3 for a memory response error.

## Producer contract

| Stream | Input | Preferred contexts on each core |
| --- | --- | --- |
| 0, training | `in_data[79:0]` | 0, 1, 2 |
| 1, inference | `in_data[159:80]` | 3 |

On a rising edge with reset low, each stream transfers when its `in_valid`
and `in_ready` are both high. Keep valid, data and `in_last` stable until
transfer or reset. Each input has one buffer, which can issue and refill on
the same edge. An accepted descriptor with `in_last` set closes admission
on that stream through the retirement of **all** its outstanding work.
The other stream can still progress. Order dependent work using barriers.
Avoid unordered writes and coordinate dependencies between streams and
the host externally. Completion order within a stage may vary.

An empty buffer and no owned contexts assert `idle` for that stream.
A nonzero completion sets the owner's sticky `failed` bit, even on a
borrowed context. Errors retire normally. Hold back the next stage until
idle if its submission depends on success. Synchronous active-high reset
clears failures, barriers and buffers and discards in-flight commands.
Already committed SRAM stores survive reset.

Each stream searches from its own core pointer, preferring its home
contexts across all cores before borrowing. It advances to the core after
the one selected. If both streams select the same context, the loser
retries on the remaining free contexts. With a single free context, the
winner alternates on contested grants. A continuously buffered stream
gets a context within two grant opportunities if contexts keep opening.
The elapsed number of clock cycles depends on context availability.

## Directed replay

Run from the study root using Python 3 and the standard library.

```text
python3 -B -S rtl/audit.py
python3 -B -S rtl/audit.py --rtl
```

The first command verifies normalized source hashes, coverage requirements
and the expected list of negative controls in [results.json](results.json).
The second requires `iverilog` and `vvp` on PATH. It compiles the full RTL
with the three IHP simulation sources under `memory/models` and
`-g2012 -DFUNCTIONAL`. It replays four configurations, checks every saved
counter and requires each of 11 mutated dispatcher copies to trigger its
designated assertion in the eight-core linear case. A timeout, compile
failure or unrelated assertion fails replay. Icarus 12.0 on Linux and
13.0 on Windows reproduced the same counters.

| Cores | XOR | Peak contexts | Accepted | Retired | Reset flush | Stores | Single-slot contests | Dual issue cycles |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 0 | 16 | 177 | 159 | 18 | 156 | 9 | 56 |
| 4 | 1 | 16 | 177 | 159 | 18 | 156 | 49 | 36 |
| 8 | 0 | 32 | 229 | 195 | 34 | 192 | 21 | 58 |
| 8 | 1 | 32 | 229 | 195 | 34 | 192 | 23 | 57 |

The [bench](tests/tb_dispatch.sv) independently predicts placement with a
two-pass scan and checks input stability, barrier release, borrowing,
same-cycle refill, simultaneous retirement, stalled core requests and
backpressured host replies. Each successful job must commit one store at
the predicted address with the expected BF16 or DOT2 result. Three
intentional failures per configuration retire without stores. They cover
a zero term count on a borrowed lane, an infinite floating operand and
a flipped parity bit inside the IHP functional model. Host reads verify
that sentinel values survive each failure. Reset also flushes every
occupied context plus both input buffers before a successful restart.

The directed bursts scale with the context count and include artificial
stalls. Their cycle counts cannot measure workload speedup. This test
covers selected input sequences and functional macro models. Physical
timing, exhaustive arithmetic and arbitrary schedules are outside its scope.
