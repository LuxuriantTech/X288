# M12 R4 quad

Each of four independent descriptor slots maps to one accumulator ID on the
single R3 core. Three round-robin arbiters choose one descriptor to validate,
one operation to issue and one SRAM request to present. These choices may
belong to different slots in the same cycle. A stalled request keeps its
winner. A slot remains occupied until its completion transfers or reset
flushes it.

## Execution

Both last addresses are checked before the first memory access. Each check
uses the full 17-bit sum of a 12-bit base and an 8-by-8-bit product. The
first operation loads the accumulator with zero or the unrounded destination
word. Each subsequent operation follows its two operand reads and waits for
the core reply before advancing the term. The final reply supplies the store
value. No extra accumulator read is required.

The SRAM interface permits one outstanding request. A reply can coincide
with a new request from a different slot. A write commits on acceptance.
A failed acknowledgement reports code 3 without rolling back that write.
Reset drops unaccepted requests, pending replies and unfinished descriptors.
The memory and core must share the synchronous reset.

Floating-point inputs are checked before conversion. Operand rounding uses
the highest discarded bit as guard and the remaining bits
as sticky. A tie rounds toward an even BF16 significand. The sign of A can
then be inverted. The R3 arithmetic lane returns positive zero for an exact
zero sum. ReLU clamps negatives and either zero, and a gate opens only for a
strictly positive valid FP32 value. Inexact alone is successful. DOT2 uses
the original low two bytes and bypasses floating-point checks. See
[the interface](../INTERFACE.md) for descriptor fields and status codes.

## Replay

Run from the study root. The archive audit uses only the Python standard
library. RTL replay uses Icarus Verilog and vvp. The optional synthesis
replay also requires yosys or yowasp-yosys on PATH.

```text
python -B -S quad/audit.py
python -B -S quad/audit.py --rtl
python -B -S quad/audit.py --rtl --synth
```

The archive audit checks normalized source hashes, coverage and the list
of expected failures against [results.json](results.json). RTL replay runs
[tb_quad.sv](tb_quad.sv) and 12 isolated RTL mutations. Each mutation must
compile and fail its designated assertion. A timeout or unrelated failure
fails the audit. Synthesis replay builds a temporary generic netlist with
Yosys using `synth -top m12_quad -noabc` and `check -assert`, then runs the
same directed bench. The recorded runs used Icarus Verilog 13.0 and
Yosys 0.72.

## Directed evidence

The bench checks 44 completions across 11 four-slot batches. It checks
data, status, traffic totals and partial completion retirement. Cases cover
both address limits, stride and broadcast, 255 terms, BF16 rounding,
FP32 seeding, unsupported inputs, arithmetic range faults, signed DOT2
wraparound, gate and ReLU behavior, and read and write response faults.
Five additional reset scenarios flush a blocked request, an outstanding
read, an in-flight core operation, a committed write awaiting its reply
and a held completion.

Both simulations covered 4,057 cycles, 593 reads and 25 writes including
the reset scenarios. They observed 552 cycles of request backpressure,
620 cycles waiting for delayed memory responses and 56 simultaneous
response and request transfers. These are counts from a synthetic latency
schedule. The checks establish directed behavior only. They do not measure
cluster throughput, prove equivalence or establish physical timing.
