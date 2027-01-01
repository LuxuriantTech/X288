# Concurrent workload campaign

From the R4 root, run `python3 -B -S tests/campaign.py` to analyze every event in [50 compressed traces](traces) and reproduce [results.json](results.json) byte for byte. Run `python3 -B -S tests/test_campaign.py` for seven negative tests. The expected store values are computed on the host. The generated simulator input contains the initial SRAM image, descriptors, stage boundaries and readback addresses.

With Icarus and vvp installed, `--rtl` replays the two hardware cases and two direct striped cases (one per bank map). `--full` replays all 50 and checks their uncompressed event bytes. `--record` overwrites the trace set and summary for intentional fixture development only. Use a disposable working copy for regeneration. Run the root audit as well to check component contracts, CPU references, netlist outputs and integrity.

## What is compared

The clock counter starts after preload. Cycle 0 is the first submission opportunity. The total is the cycle after the last completion. Descriptors are supplied whenever the selected policy permits. This includes admission, bank stalls, dependent stages and write responses. Host preparation and result readout lie outside this interval. In the hardware cases the producer can offer one item per stream per cycle.

| Testbench mode | Direct lane policy | Hardware use |
| --- | --- | --- |
| 0 | Serial, cores 0–1 train and 2–3 infer | |
| 1 | Same reservation, simultaneous start | |
| 2 | Serial, all lanes available to one stream at a time | Training first, then inference |
| 3 | Prefer two cores each, lend free lanes | |
| 4 | Prefer three cores for training, one for inference, lend free lanes | |
| 5 | Each core prefers two slots per stream, lend free lanes | |
| 6 | Each core prefers three training slots, one inference slot, lend free lanes | Both streams offered |
| 7 | As mode 1 with one active context per core | |

Direct cases drive the wide cluster from the testbench. Hardware cases use the synthesizable [dispatcher](../dispatch/m12_dispatch.v). Only the producer timing changes between hardware cases 2 and 6. The physical dispatcher always implements its own arbitration. It uses low-bit banks.

- 16 baseline traces cover all eight direct modes under low-bit and XOR banking.
- 16 more direct traces repeat modes 2 and 6 under low-bit banking with eight alternate within-stage permutations.
- 18 hardware traces cover the serial and parallel versions of the original order and all eight permutations.

The original direct comparison reuses two baseline traces. Thus there are 18 paired comparisons in 50 runs. For each pair the stimulus digests must match. Order 0 retains the generated program order. Orders 1–8 sort independent descriptors using a stable digest of the order number, stage label and descriptor. They change neither stage dependencies nor input data. They are sensitivity checks, not independent workload samples.

## Trace format

Each gzip member is a text stream. A lane is four times the core index plus its context. Cycle indices and addresses are decimal. Payload words are hexadecimal.

| Record | Meaning |
| --- | --- |
| `C cycle lane job` | Cluster accepts a descriptor, indexed in the flattened program |
| `A cycle lane op` | Core issue, 0 for seed, 1 for BF16 and 2 for DOT2 |
| `R cycle lane address` | Read request granted |
| `S cycle lane address` | Request waiting, retained to the next clock |
| `W cycle lane address value` | Committed write |
| `D cycle lane` | Descriptor retires |
| `Z total` | Drained run, end of timing |
| `H address value` | Host readback after timing |

The checker reconstructs each lane's accesses, outstanding requests, permitted issue codes, stream ordering, bank occupancy, intermediate stores and final memory. It rejects duplicate launches and ports, missing arithmetic or readback, altered stores or addresses and time reversal. Overlap counts the intersection of cycle sets with non-seed operations, once per cycle. Stalls are counted per waiting port per cycle. Cross-core reads refer to the most recent writer, excluding initial host data. No two streams share an address in these programs.
