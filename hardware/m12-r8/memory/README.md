# M12 R8 single-port bank

`m12_bank.v` connects three requesters to one IHP 512 x 32 synchronous SRAM
(2 KiB). Source i owns bit i, address bits [9i+8:9i] and data bits
[32i+31:32i]. Addresses index whole words. Keep each valid request and its
payload stable until accepted or reset.

At a rising edge, the asserted `req_ready` bit accepts its valid request.
At most one source wins. During the cycle immediately after that edge,
`rsp_valid` identifies the same source. The macro registers the read data.
Writes acknowledge with zero, and idle cycles have zero response bits and
data. Consecutive responses can keep a bit high across successive cycles.
There is no response backpressure. Active-high reset masks grants, accesses
and responses. Hold reset through a rising edge to clear the arbitration and
response state. The SRAM retains contents across reset. Initial contents are
unspecified.

With `FAIR=1` (default), the search starts at 0 after reset and rotates to
the successor of each winner. Idle cycles preserve priority. A continuously
valid request can lose at most two grants before acceptance in the absence
of reset. With `FAIR=0`, priority is always 0, 1, 2. Continuous traffic from
source 0 can starve both other sources.

## Replay

From the R8 directory, use Python 3.11+ with its standard library.

```sh
python memory/audit.py
python memory/audit.py --rtl
```

The first command checks source hashes, vendor files and regenerated
reference traces against `verified.json`. The second also requires
`iverilog` and `vvp` on PATH. It compiles each parameter setting with
`-g2012 -DFUNCTIONAL` and runs it in a temporary directory. The recorded
run used Python 3.14.11 and Icarus Verilog 13.0.

A Python queue and a 512-word scoreboard independently predict every grant,
response and data value. The testbench checks the macro pins, previous
response before each edge and new response after it. Each mode covers all
reachable priority and request-mask combinations, full-array initialization
and readback, same-word writes followed by reads, resets with writes pending,
3,072 cycles of three-way saturation, 12,000 randomized steps with held
requests, and a final full-array readback. The random generator uses xorshift32
with seed `0x28812008`. Arbitration affects which requests remain pending, so
the complete randomized workloads differ between modes.

| Mode | Checked cycles | Grants in saturation (0, 1, 2) | Longest bypass streak (0, 1, 2) |
| --- | ---: | --- | --- |
| Round robin | 16,721 | 1,024 / 1,024 / 1,024 | 2 / 2 / 2 |
| Fixed priority | 16,721 | 3,072 / 0 / 0 | 0 / 3,072 / 3,072 |

These are functional simulations. The streaks are observations over the
recorded traces. No timing, power, silicon or system-throughput result
follows from these runs.

## IHP files

The two Verilog files in `models/`, their Apache 2.0 `LICENSE` and the
original `provenance.json` are byte-for-byte copies from the R7 transfer
bundle at `reference/r5/memory/models/`. The manifest identifies
[IHP Open PDK revision e73adb4](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26).
It also lists a 512 x 8 macro used by the earlier bundle. That file is
outside the R8 bank dependency set and is omitted. The audit pins the
original manifest digest and checks the sizes and SHA-256 hashes of the
three included vendor files.

For synthesis, bind `u_sram` to the corresponding IHP macro cell.
The behavioral array in `models/` serves functional simulation only.
`A_DLY` is high, all write-mask bits are high and BIST is disabled.
