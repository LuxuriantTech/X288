# Two-stream hardware dispatcher

[m12_dispatch.v](m12_dispatch.v) wraps one four-core R4 cluster with linear
bank selection. It exposes two 80-bit descriptor inputs in place of sixteen,
reducing the descriptor data bus from 1,280 bits to 160. The separate host
interface passes directly to the cluster. See [the interface](../INTERFACE.md)
for descriptor fields, storage semantics and supported arithmetic.

## Producer contract

| Stream | Input slice | Preferred context on each core |
| --- | --- | --- |
| 0, training | in_data[79:0] | 0, 1, 2 |
| 1, inference | in_data[159:80] | 3 |

All transfers use rising clock edges with reset low. For stream s, present
one descriptor with in_valid[s] high. Keep its data, in_last[s] and valid
stable through the edge on which in_ready[s] is high. A descriptor can be
accepted into the one-entry input buffer before a core is available. The
buffer can issue and refill on the same edge.

Assert in_last[s] with the final descriptor of a stage. Its transfer closes
that stream to further inputs until every accepted descriptor in that stage
has retired, including the marked one. The other stream remains eligible.
Independent commands within a stage may complete out of order. Producers
must separate dependent commands into stages, coordinate dependencies across
streams externally and avoid unordered writes. A producer may present the
next stage while stalled. It must keep that input stable until acceptance.
For software that needs to check success before continuing, withhold that
input and inspect failed when idle goes high.

- idle[s] means the registered buffer and every issued slot for stream s are
  empty. Sample after the acceptance edge. A pending external input which
  has yet to transfer does not count as outstanding.
- failed[s] latches any nonzero completion code for that stream. Errors
  retire normally. They neither cancel queued work nor block new stages.
  Individual codes are internal. Synchronous reset clears both failure bits,
  discards buffered and in-flight work, opens both barriers and preserves
  committed SRAM writes. Input admission is disabled during reset.
- The host can initialize and inspect memory with both streams idle and
  in_valid low. The dispatcher provides no host/compute dependency tracking.

## Arbitration

Each stream starts at core zero and advances its own pointer to the core
after its last grant. Search starts at that pointer and wraps once, choosing
the lowest eligible context on the selected core. A stream uses its preferred
contexts first, then borrows idle contexts of the other class. If both
choose the same lane, a second search places one stream on another free
lane. When only one lane is free, the winner alternates across contested
grants. A continuously queued stream therefore gets a slot within two
grant opportunities assuming the cluster keeps releasing slots.

The cluster advertises empty slots from registered state. The dispatcher
issues only to those slots, up to one command per stream per cycle.
External ready depends on occupancy and grants, independently of external
valid and data. Two ownership masks route simultaneous completions,
including errors on borrowed slots. The cluster always has permission to
retire. Neither input can stall the other's completion.

## Directed replay

Run from the study root.

```text
python -B -S dispatch/audit.py
python -B -S dispatch/audit.py --rtl
```

The first command checks source hashes, coverage and negative controls
against [results.json](results.json) using only the Python standard library.
The second compiles the complete cluster with Icarus Verilog and runs the
[directed test](tb_dispatch.sv). It also compiles eight isolated mutations
in temporary files. Each must trigger its designated assertion. Compilation
errors, timeouts and unrelated failures fail the audit.

The run with Icarus Verilog 13.0 accepted 136 descriptors in 895 cycles.
Of these, 118 retired, including two intentional errors. Reset flushed 16
issued commands and two buffered descriptors. There were 38 dual-issue
cycles, five contested single-slot grants, ten training grants on borrowed
lanes and 35 inference grants on borrowed lanes. The bench counted 243
stream-cycles with a pending input blocked by its barrier and 16 grants
while the other stream was fenced. The trace includes host access and
deliberate stalls, so these counts describe the directed test only.
