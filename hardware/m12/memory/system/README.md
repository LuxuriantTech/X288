# Four-core memory and arithmetic demonstrator

[The synthesizable top](x288_cluster.sv) instantiates four [vector engines](../rtl/x288_vector.sv) and their [address maps](../rtl/x288_hbm_map.sv). It accepts four independent host descriptors and serializes the engines' memory transfers onto a single 64-bit request port. The cores can work concurrently. Only one transfer may be outstanding across the cluster. This is a reduced functional prototype. It has no production HBM PHY, DRAM timing model, cache, virtual memory, coherence, floating-point training pipeline or general GPU instruction set.

## Interface and guarantees

All transfers use rising-edge valid/ready handshakes. Channel i occupies bits `[i*WIDTH +: WIDTH]` of each packed host bus. The two-bit opcode, three 41-bit byte addresses, 16-bit beat count and signed 16-bit scale use the [vector descriptor semantics](../rtl/README.md). Each core reports its own completion status. Software must synchronize dependencies across streams. There is no hardware exclusion for overlapping descriptors from different cores.

A round-robin pointer starts at core zero. If the stack port stalls, the winning index is locked until acceptance. The selected engine holds its payload. The pointer advances to the successor of each accepted owner, and only that owner receives the response. A continuously requesting engine can be passed by at most three accepted requests from other cores, assuming the peer eventually accepts requests and returns responses. This bound counts transfers, not cycles. A stalled peer can stop all four streams.

The address interface exposes the 41-bit logical byte address for diagnostics, a five-bit physical stack number and a 36-bit local byte offset. The memory peer must select data by the physical pair. Each accepted read or write requires one response. Write success is acknowledged explicitly. The peer must hold a response until accepted. It must not deliver same-cycle-only responses.

Reset is synchronous and shared with the memory peer. Reset cancels unaccepted grants, in-flight work and unconsumed completions. The peer must discard responses for cancelled transfers. An untagged stale response that arrives during new work cannot be distinguished from the current response. Previously committed writes persist. No command-level rollback is provided.

## Contention and arithmetic tests

[run.py](run.py) builds a host reference using independent stripe arithmetic, Python signed integer math and a logical memory dictionary. It translates touched words into a sorted sparse physical table. [tb_cluster.sv](tb_cluster.sv) searches that table by stack and local byte, checks each logical and physical request against its own core's reference sequence, compares every read and attempted write, and checks all final cells. Writes commit on successful acknowledgement. Delayed responses, request stalls and host completion stalls are deterministic.

The first stream arrives ahead of new contenders while its request is blocked. The bench checks the entire stalled payload, rotates expected priority independently, verifies the response owner, counts bypasses and blocks unexpected memory traffic. Two preliminary reset cases abandon a stalled grant and an accepted read. The counted program then tests signed dot products, saturating integer updates, in-place destinations, dependent readback, quadrant crossings, the final legal word, bounds, alignment, overlap and invalid descriptors. It injects an A-read fault, a B-read fault and a write fault. The model checks partial writes preceding each error.

[Recorded results](results.json) are per configuration. Each sparse table has 1,601 words. The capacity labels describe the logical address range. They do not measure installed or fully simulated storage.

| Quantity | 3 stacks per quadrant, 48 GiB each | 5 stacks per quadrant, 64 GiB each |
| --- | ---: | ---: |
| Addressable GiB | 576 | 1,280 |
| Physical stack IDs exercised | 12 | 20 |
| Descriptor completions | 48 | 48 |
| Rejected descriptors / injected errors | 12 / 3 | 12 / 3 |
| Reads / attempted writes | 4,337 / 755 | 4,337 / 755 |
| Successful writes | 754 | 754 |
| Contested grants / total grants | 5,036 / 5,092 | 5,036 / 5,092 |
| Maximum bypass count | 3 | 3 |
| Dependent readback commands | 16 | 16 |

The two preliminary resets are outside the transfer counts. Simulation cycles reflect the testbench's chosen stall schedule. They cannot establish production bandwidth, clock frequency or energy.

## Live supervised learning example

[learn.py](learn.py) exchanges messages with a running Icarus simulation of [tb_learn.sv](tb_learn.sv). The CPU generates targets from a fixed four-by-four signed integer teacher matrix. Four orthogonal signed training inputs span the four input dimensions. Four separate features are used only for scoring. The deliberately simple, noiseless task illustrates data flow and arithmetic correctness. It is not evidence of large-model learning quality.

Each engine owns a four-lane weight row in its own quadrant, with separate input and prediction cells. All 12 physical cells start at zero. The host writes only feature or gradient words and submits all four row descriptors together. Dot results come from actual simulated memory writes. The CPU computes the difference between each RTL prediction and its target. It scales that error by one eighth, rounding nonzero magnitudes away from zero, then multiplies by the input vector. The engines perform an in-place saturating update with scale one. Subsequent dot products reread those same weight cells. An independent CPU calculation using the residual between the teacher and reference weights checks every update and prediction. It never writes reference weights into the simulated memory.

The host orchestrates six epochs of four samples each. It computes the sum of squared errors over four features and four outputs before training and after each epoch. Both configurations produced the same [recorded trajectory](learning.json).

| Epoch | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Training SSE | 21,504 | 4,896 | 1,056 | 160 | 16 | 0 | 0 |
| Held-out SSE | 48,704 | 11,384 | 2,412 | 384 | 50 | 0 | 0 |

Each configuration completed 320 dot and 96 update descriptors, with 832 reads, 416 writes and 1,144 contested grants. The final 16 integers match the teacher exactly. Loss, gradient construction and scheduling run on the CPU. The RTL supplies memory traffic, signed dot products and saturating updates.

## Reproduction

Run from the repository root with Python 3.10 or later and Icarus Verilog on PATH. The tests use only the Python standard library. The recorded runs used Icarus 13.0.

```console
python -B system/run.py --check system/results.json
python -B system/learn.py --check system/learning.json
```

Each command regenerates both configurations in temporary directories, invokes the simulator and compares the parsed evidence with the archived JSON. Use `--scratch PATH` for a chosen temporary parent or `--out PATH` to save a fresh result elsewhere. The following optional Yosys check elaborates the default top and checks its RTL structure. It excludes both simulation benches and provides no physical implementation result.

```console
yosys -p "read_verilog -sv rtl/x288_hbm_map.sv rtl/x288_vector.sv system/x288_cluster.sv; hierarchy -check -top x288_cluster; proc; opt; check -assert; stat"
```
