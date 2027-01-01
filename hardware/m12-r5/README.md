# X288 M12 R5 | Eight mixed cores and 16 hard SRAM macros

[15-page design review](X288-M12-R5-EN.pdf) · [Interactive results](https://github.com/LuxuriantTech/X288/releases/download/m12-r5/Explore-M12-R5.html) · [GDS download](https://github.com/LuxuriantTech/X288/releases/download/m12-r5/M12-R5-aligned.gds.gz) · [Full archive](https://github.com/LuxuriantTech/X288/releases/tag/m12-r5)

R5 connects eight BF16/INT8 cores to eight IHP data arrays and eight parity arrays. R4 stopped at the SRAM pins in its physical study. R5 includes the hard macro layouts, the power distribution grid and the routed logic in one GDS. A second design with the memory system alone isolates the bank and supply connections.

**R5 is a hardware research prototype.** Its physical views use the public IHP SG13G2 process at 130 nm. The design has no fabrication signoff. There is no 2 nm process result, HBM implementation, manufactured X288 or comparison against commercial GPUs in this release.

![Dispatcher, compute cores, SRAM and separate supply rails](architecture.svg)

## What changes with eight cores?

| Same two programs, eight banks, low-bit addressing | Four cores | Eight cores |
| --- | ---: | ---: |
| Execution contexts | 16 | 32 |
| Serial elapsed cycles | 62,398 | 40,591 |
| Concurrent elapsed cycles | 61,110 | 39,592 |
| Concurrent inference finishes | 13,181 | 7,824 |

Doubling the cores and contexts reduces concurrent cycles by **35.21%** with the same SRAM capacity, banks, data and command order. Both columns use R5. The change in bank count and workloads since R4 prevents a direct revision-to-revision comparison.

On eight cores, concurrent submission saves 999 cycles, or 2.46%, versus submitting training first. Both types of arithmetic issue in 3,354 common cycles. Inference finishes earlier and training finishes 4,680 cycles later. These [resident measurements](tests/README.md) exclude input loading and readout. They do not measure throughput on silicon.

## Four models, four different questions

| Program | What runs on the RTL | Result |
| --- | --- | --- |
| [217-parameter stripe network](training/README.md) | Forward pass, backpropagation and eight updates alongside inference | 21 to 30 correct on 32 held-out synthetic images. All 217 parameters change. |
| [650-coefficient digit classifier](inference/README.md) | 50 batches on the full Optdigits test split | All 17,970 scores agree with the reference. 1,676 of 1,797 classes are correct (93.27%). |
| [1,210-parameter digit network](network/README.md) | Four updates of all parameters on the same ten examples | Loss falls and 1,018 parameters change. The 20-image check stays at 17 correct. Full CPU evaluation of the returned weights **falls from 1,594 to 1,588** correct. |
| [76,810-parameter digit network](stream/README.md) | 32 successive tiles of weights, 15 images, all 150 final scores | 14/15 correct on RTL. A separate CPU replay classifies 1,758/1,797 correctly. Only the output layer is fitted. |

The full set of parameters for the largest model would require about 300 KiB at one word per parameter. The shared store holds 16 KiB of data and another 4 KiB of parity. Keeping the input and partial scores in SRAM allows the host to replace 2,400 weights at each tile boundary. Pipelining host requests on the physical design's low-bit map reduces total simulated cycles from 718,198 to 640,156. XOR banking plus pipelining reaches 619,740 in an RTL variant. The simulated host has no external DRAM latency.

## Inspect the implementation

- [Command format and host interface](INTERFACE.md) and [compute RTL](rtl/README.md) describe dual admission, four contexts per core, data dependencies and reset.
- [Shared SRAM and error checks](memory/README.md) document one parity bit per nibble, fair arbitration and how the simulation detects 328 of 344 injected faults per configuration. The remaining 16 deliberately flip two bits in one nibble.
- [Layout, power and timing](physical/README.md) cover the initial and aligned implementations, negative controls, electrical limits and the route replay. The 1.20 V grid connects the array and logic supplies. Modeled voltage drops use assumed currents.
- [Open the downloaded HTML](Explore-M12-R5.html) locally to compare schedules, inspect each digit, follow partial scores and distinguish execution clocks from host traffic. No server, external font or network request is needed.

## Reproduce the results

Use Python 3.11 or newer from this directory. The first command checks the manifest, numerical references, all captured results, physical reports and explorer without network access. The next two require Icarus Verilog and vvp.

```sh
python -B -S audit.py
python -B -S audit.py --rtl
python -B -S audit.py --full
```

The short RTL regression runs the component suites, fault controls and three selected workloads. The full command simulates all 66 program runs. Mapped logic, place and route, power analysis, optional NumPy refitting and PDF rendering use separate tools. See the [physical replay](physical/README.md) and [model fit](stream/README.md). To render the report, use ReportLab 4.4.10 and run `python -B report.py`. Rebuild the viewer with `python -B -S viewer.py`.

Original code and RTL use [Apache 2.0](LICENSE). See [NOTICE](NOTICE) for IHP, IBM Plex and the UCI dataset by E. Alpaydin and C. Kaynak, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The [hardware prerelease](https://github.com/LuxuriantTech/X288/releases/tag/m12-r5) is separate from the software release series.
