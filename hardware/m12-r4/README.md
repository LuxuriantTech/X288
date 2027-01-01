# X288 M12 R4 | Four mixed cores sharing one SRAM

[Design review, 12 pages](X288-M12-R4-EN.pdf) · [Download the offline explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r4/Explore-M12-R4.html) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r4) · [Interface](INTERFACE.md)

R4 runs an entire small training problem and a separate inference workload at the same time. It connects four mixed BF16/INT8 cores, 16 execution contexts and a shared four-bank SRAM behind a two-stream hardware dispatcher. The testbench supplies descriptors, waits for completion and checks results. The RTL computes the forward and backward passes and changes every trainable parameter.

**The two jobs finish 805 cycles earlier together. Training finishes 8,521 cycles later.** The workloads are synthetic. This hardware experiment measures resident execution in simulation. It provides no comparison with a commercial GPU.

| Same hardware and input, original order | Training finishes | Inference finishes | Both finished |
| --- | ---: | ---: | ---: |
| All four cores, training then inference | 15,030 | 24,356 | 24,356 |
| Both streams ready from the start | 23,551 | 10,990 | 23,551 |
| Change in cycles | +8,521 | −13,366 | −805 |

The elapsed cycle count falls **3.31%**. The reciprocal rate of completed pairs increases **3.42%** at a fixed clock. The jobs issue both kinds of arithmetic on 888 common cycles. Inference alone occupies 9,326 cycles in the serial run, so its earlier finish comes from avoiding the queue. The parallel run includes competition for cores and banks. Preload, readback and host delays are excluded.

The [complete traces](tests/README.md) include eight further matched command orders. Their throughput gains range from 1.48% to 3.14%, with a median of 2.70%. They vary ordering within fixed stages of the same networks. They supply no evidence of speedup on transformers or unrelated programs.

## What was built

![R4 dispatcher, sixteen execution contexts and four shared memory banks](architecture.svg)

| Source | Responsibility |
| --- | --- |
| [Two-stream dispatcher](dispatch/README.md) | Accept two 80-bit descriptor streams. Rotate preferred lanes, lend idle slots, enforce per-stream barriers and latch failures. |
| [Cluster](rtl/m12_cluster.v) and [quad](quad/README.md) | Four instances of the mixed R3 core. Each shares one datapath and memory port among four independent contexts. |
| [Shared storage](memory/README.md) | 4,096 × 32-bit words with 512 bytes of parity, four synchronous banks, four compute ports and a host port. |
| [Programs and references](workload/README.md) | Synthetic signed XOR training and frozen-template digit classification, deterministic data, gradients and bit-level references. |
| [Integration](verification/README.md) | Resets, stalls, conflicts, invalid descriptors, parity, arithmetic and post-commit errors on both address maps. |
| [Logical synthesis and physical replay](physical/README.md) | Inferred memory in Yosys and separate routed logic with explicit RAM ports on an academic platform. |

The workloads use different word ranges of the same storage. There is no hardware protection between streams. The host must preserve dependencies and avoid conflicting writes. The main run includes 12,462 reads of values most recently produced by a different core, all within the relevant stream.

- **Training.** The 2–6–1 ReLU network performs 12 full-batch SGD updates on 16 examples. All 25 weights and biases change. Half mean squared error falls from 1.289951 to 0.091752. Correct signs rise from 8 to 16 on the training set. This measures fitting only.
- **Inference.** The cores compute all 600 scores for 60 perturbed 5 × 7 digits using packed signed INT8 products. Host argmax gives 58 correct. The two errors also occur in the reference. The classifier never consumes the trained XOR weights.
- **Functional depth.** All 50 RTL runs check every one of 4,029 stores and 859 final words. The optimized design with RAM and the final routed dispatch netlist with separate synchronous RAM models both reproduce the two main cycle counts and all 859 readback words. Gate simulation uses zero delay. Static timing is separate.

## Verify the download

Run inside this directory, or inside `hardware/m12-r4` in a clean checkout. Use Python 3.11 or newer without optimization. Plain verification needs only the standard library. The manifest covers every regular release file except itself and Python bytecode. Write logs outside this directory.

```sh
python3 -B -S audit.py
python3 -B -S audit.py --rtl
python3 -B -S audit.py --full --synth
```

The first command checks the archived evidence. The second requires `iverilog` and `vvp` and adds component tests and four fresh complete runs. The third runs all 50 schedules and requires `yosys` for synthesis. Physical re-extraction and cell-level replay are optional and have [separate instructions](physical/README.md). No audit accesses the network.

Open [Explore-M12-R4.html](Explore-M12-R4.html) in a browser after downloading. The HTML works offline. To rebuild the viewer, run `python3 -B -S viewer.py`. To rebuild the PDF, install ReportLab 4.4.10 in a separate environment and run `python3 -B report.py` with site packages enabled. Fonts are included.

## Physical scope

The main routed logic has 75,687 standard cells. It passes the tested 2.55 ns clock with early and late cell delays shifted by 5%. Two setup endpoints fail at 2.50 ns under the same shift. The single typical library, skipped enclosure checks and external memory boundary preclude manufacturing signoff. No SRAM macro, complete power grid, HBM controller, host link, complete GPU, measured energy or fabricated X288 is included. The 576 GB package remains an earlier design study. No MLPerf run is claimed.

Original software and Verilog use [Apache 2.0](LICENSE). See [NOTICE](NOTICE) for third-party terms and research limitations.
