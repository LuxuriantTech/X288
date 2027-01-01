# Ardoise X288

X288 studies efficient language model inference and full training. The hardware project and CUDA experiments have separate evidence and version histories.

## M12 R8 | Arbitrated SRAM and physical synthesis

[14-page design review](hardware/m12-r8/X288-M12-R8-EN.pdf) · [Hardware and tests](hardware/m12-r8/README.md) · [Cycle measurements](hardware/m12-r8/X288-M12-R8-cycles.csv) · [Offline bank explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r8/Explore-M12-R8.html) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r8)

A complete forward block now runs through **32 single-port SRAMs** with independent three-client arbitration. With overlapping input, eight row engines cut simulated time from **4,446 to 1,522 clocks** compared with one engine on the same R8 architecture. Both variants return the same values. R7 used idealized storage and different side logic, and took 1,161 clocks.

[![R8 placement of 256 repeated core tiles and 32 SRAMs](hardware/m12-r8/synthesis/results/floorplan.svg)](hardware/m12-r8/synthesis/README.md)

The [placed hierarchy](hardware/m12-r8/synthesis/README.md) uses IHP SG13G2 at 130 nm. It contains 1,869,248 mapped standard cells and 32 memory macros. A separate [single-bank implementation](hardware/m12-r8/physical/README.md) reached detailed routing and timing extraction. Full-block routing, timing, power and manufacturing validation remain open.

## M12 R7 | A full Transformer block on 256 simulated cores

[14-page design review](hardware/m12-r7/X288-M12-R7-EN.pdf) · [Hardware and tests](hardware/m12-r7/README.md) · [Cycle measurements](hardware/m12-r7/X288-M12-R7-cycles.csv) · [Offline explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r7/Explore-M12-R7.html) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r7)

R7 runs one complete causal forward block on **256 simulated cores**. The serial eight-bit schedule takes 2,835 clocks. Overlapping transfers and feeding the last projection in pairs reduces this to 2,185 at the same precision. Packing the fixture’s weights without loss reduces the count to **1,161 clocks**. The comparison includes input and output on the same R7 port.

[![R7 data flow through memory, the 256-core array and side operations](hardware/m12-r7/architecture.svg)](hardware/m12-r7/block/README.md)

[Two distinct inputs](hardware/m12-r7/block/pairs.json) reuse one set of weights in **1,883 clocks** instead of 2,322 for two optimized cold runs. Both outputs match exactly. These are digital simulation clocks for a small synthetic decoder with behavioral storage. Physical timing, energy and model-level inference remain unmeasured on X288.

## M12 R6 | 256 simulated cores and five Qwen3 checkpoints

[14-page design review](hardware/m12-r6/X288-M12-R6-EN.pdf) · [Hardware and tests](hardware/m12-r6/README.md) · [Run in Colab](https://colab.research.google.com/github/LuxuriantTech/X288/blob/m12-r6/hardware/m12-r6/X288-M12-R6-Colab.ipynb) · [Offline explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r6/Explore-M12-R6.html) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r6)

R6 connects 32 islands in a single RTL simulation. **All 256 cores** held work together, with a peak of 64 simultaneous arithmetic issues. The [matched tile experiment](hardware/m12-r6/bridge/README.md) shows that sending a common input vector once reduces total cycles from **5,914 to 3,674** on one eight-core island, including operand writes and readback.

[![R6 interface, 32 islands, mixed compute and local SRAM](hardware/m12-r6/architecture.svg)](hardware/m12-r6/rtl/README.md)

Google Colab assigned an **A100-SXM4-40GB** on all three G4 requests. The A100 ran [54 projection simulations](hardware/m12-r6/sim/README.md), [eight full classifier training runs](hardware/m12-r6/training/README.md) and [Qwen3 inference](hardware/m12-r6/inference/README.md) from 0.6B to 14B. Qwen3-14B decoded at 18.86 tokens/s on this host. The models ran directly in PyTorch. The project makes no silicon speed or power claim.

## M12 R5 | Eight mixed cores, IHP SRAM and power delivery

[15-page design review](hardware/m12-r5/X288-M12-R5-EN.pdf) · [Hardware and tests](hardware/m12-r5/README.md) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r5) · [Offline explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r5/Explore-M12-R5.html) · [GDS layout](https://github.com/LuxuriantTech/X288/releases/download/m12-r5/M12-R5-aligned.gds.gz)

R5 connects **eight mixed BF16/INT8 cores** to eight data arrays and eight parity arrays. The [physical study](hardware/m12-r5/physical/README.md) includes hard SRAM layouts, a shared supply grid and independent connectivity checks from the exported GDS. It uses public IHP SG13G2 process data at 130 nm. The design has no fabrication signoff.

[![R5 dispatcher, eight mixed cores and 16 IHP memory macros](hardware/m12-r5/architecture.svg)](hardware/m12-r5/INTERFACE.md)

On identical resident programs and eight banks, the four-core control takes 61,110 cycles. Eight cores take **39,592 cycles, a 35.21% reduction** in RTL simulation. The integer classifier recognizes 1,676 of 1,797 held-out digits. The [larger training run](hardware/m12-r5/network/README.md) reduces loss but costs six correct CPU classifications. A separate [76,810-parameter network](hardware/m12-r5/stream/README.md) runs in 32 tiles on 15 test images, with transfer cycles included.

## M12 R4 | Concurrent training and inference on four mixed cores

[12-page design review](hardware/m12-r4/X288-M12-R4-EN.pdf) · [Hardware and tests](hardware/m12-r4/README.md) · [Download R4](https://github.com/LuxuriantTech/X288/releases/tag/m12-r4) · [Offline explorer](https://github.com/LuxuriantTech/X288/releases/download/m12-r4/Explore-M12-R4.html)

Four BF16/INT8 cores share 16 KiB of banked SRAM. A two-stream hardware dispatcher runs full training of a small XOR network alongside an independent digit classifier. The pair completes in **23,551 simulated cycles versus 24,356 in sequence**. Inference finishes earlier, while training takes 8,521 additional cycles. Eight other matched orderings improve combined throughput by 1.48% to 3.14% on the same inputs.

[![R4 dispatcher and its four mixed cores sharing one four-bank SRAM](hardware/m12-r4/architecture.svg)](hardware/m12-r4/INTERFACE.md)

The [50 RTL runs](hardware/m12-r4/tests/README.md) check every result store. Both complete programs also reproduce the cycle counts and 859 final words in [routed logic simulation](hardware/m12-r4/physical/README.md) with external RAM models. The physical experiment stops at the memory pins. There is no manufactured X288 or measured system speed or energy result.

## M12 R3 | Registered memory requests and mixed-precision compute

[12-page design review](hardware/m12-r3/X288-M12-R3-EN.pdf) · [Hardware files and reproduction](hardware/m12-r3/README.md) · [Download R3](https://github.com/LuxuriantTech/X288/releases/tag/m12-r3) · [Timing and failed trials](hardware/m12-r3/physical/README.md)

The 64-engine INT8 test circuit passes a 2.85 ns static timing test with a 5% shift in early and late cell delays. It fails the shifted test at 2.80 ns. The rerouted R2 control has zero supported router markers but still fails setup and hold at 3.5 ns. The ideal workload takes 407 cycles in R3 versus 397 in R2. These results come from one academic GT2N library. They establish no system speed or power advantage.

A separate mixed BF16/INT8 core and a memory-fed tile pass a 1 ns design screen. Moving the proposed HBM interfaces frees 300 µm of common width after two 200 µm end reserves, with just 5 µm to spare at the tightest stack rim. The proposed 576 GB package remains a geometric model. **No production N2 implementation or X288 silicon exists.**

[![HBM placement options and pin assignment costs](hardware/m12-r3/hbm/comparison.svg)](hardware/m12-r3/hbm/README.md)

## M12 R2 | Chiplet engineering preview

[14-page design review](hardware/m12-r2/X288-M12-R2-EN.pdf) · [Design files and reproduction](hardware/m12-r2/README.md) · [Download R2](https://github.com/LuxuriantTech/X288/releases/tag/m12-r2) · [Timing evidence](hardware/m12-r2/physical/README.md)

Four 22 × 20 mm compute die reservations and twelve 48 GB stack targets fit a 74 × 70 mm interposer in this model. The two 9 mm HBM PHYs have 2 mm of shared width in reserve when their centers can move. The side PHY limits uniform growth to 0.4 mm with the centers fixed.

[![Compute die plan, memory interfaces and tile details](hardware/m12-r2/die/floorplan.svg)](hardware/m12-r2/die/README.md)

The academic GT2N experiments route a reduced 64-engine INT8 circuit and two BF16 variants. The compact four-stream feedback circuit meets a 1 ns constraint in one nominal library. The 1 GHz INT8 trial fails timing. The 3.5 ns buffered trial still has 6,638 router violations. The full chiplet remains an abstract drawing with estimated memory banks and unqualified hard IP. **No production N2 implementation or X288 silicon exists. Do not fabricate or power the design.**

## M12 R1 | Earlier carrier study

[47-page design review](hardware/m12/X288-M12-R1-EN.pdf) · [Hardware files and test guide](hardware/m12/README.md) · [KiCad project](hardware/m12/board/kicad/M12.kicad_pro) · [STEP assembly](hardware/m12/mechanical/M12-integrated.step) · [Carrier explorer](hardware/m12/Explore-M12.html)

The proposed M12 targets 576 GB of local memory with four compute dies and twelve HBM4E stacks. R1 includes a 24-layer carrier routed against a modeled pinout, a provisional N2 floorplan and an executable twelve-bank RTL subset. KiCad matched all 7,335 contacts across 37 sheets. Two HBM interfaces consume all the available width on one die edge. No foundry sign-off, working board or fabricated GPU exists. **Do not manufacture, connect or energize the design.**

[Earlier hardware studies](hardware/README.md) · [R1 release assets](https://github.com/LuxuriantTech/X288/releases/tag/m12-r1)

## v2.5.0 | Software on an RTX 4070 Ti

The following measurements are CUDA software results from one RTX 4070 Ti. They do not predict M12 performance.

[Release and downloads](https://github.com/LuxuriantTech/X288/releases/tag/v2.5.0) · [Engineering report](release25/X288-v2.5.0-EN.pdf) · [Interactive results](https://github.com/LuxuriantTech/X288/releases/download/v2.5.0/X288-v2.5.0-Demo.html) · [Detailed evidence](release25/README.md) · [Reproduce](release25/REPRODUCE.md)

## How do independent long requests perform?

Each request starts at position zero. The two versions share a resident Qwen3-8B model, 4-bit transformer weights, a K16/V8 cache format and a budget of 48 output IDs. There is no cross-request prefix reuse. All 52 prompts reached the 48-ID limit before a stop marker. All 208 timed responses (9,984 output IDs) matched the 52 fresh scalar controls. This tests greedy token identity on these inputs. It does not evaluate answer quality.

| Task | Input IDs | First token, ms | Time change | Decode rate | Stream rate | J/output ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Structured | 1,024 | 240.49 → 241.23 | +0.31% | +0.03% | -0.08% | -1.05% |
| Structured | 2,048 | 471.46 → 459.09 | -2.62% | +5.73% | +4.35% | -2.62% |
| Source | 2,048 | 484.53 → 479.28 | -1.08% | +3.00% | +2.21% | -2.21% |
| Review | 4,096 | 958.97 → 921.39 | -3.92% | +9.31% | +6.09% | -3.63% |
| Review | 8,192 | 1,963.15 → 1,923.54 | -2.02% | +13.20% | +5.11% | -4.01% |

Values run from v2.4 to v2.5. Lower time and energy are better. Higher throughput is better. The stream includes prefill, generation and gaps within a timed window. The decode rate excludes the first ID. Board energy covers a whole window and excludes host power.

![First-token time changes with paired 95% intervals](release25/first-token.svg)

At 4,096 input IDs, first-token time changed by -3.92%. The paired 95% interval was -7.14% to -0.84%. The interval lies below zero. After dropping the three families with the largest time savings, the change was -0.36%. At 8,192 input IDs, first-token time changed by -2.02%. The paired 95% interval was -2.90% to -1.07%. The interval lies below zero. After dropping the three families with the largest time savings, the change was -1.05%.

The new prefill path assigns one warp to each query or key head and processes four adjacent activation elements together. This run held 4 additional immutable matrices in 272 MiB of GPU memory. The decoder writes keys and values directly into the cache. Synthetic preflight measurements selected a grouped attention layout for 11 of 12 length and width combinations. The proposal and acceptance rules stay fixed.

## Training a decoder from scratch

| Updates | Median time, s | Speed ratio | Faster pairs | Median GPU J | Paired energy change | Final loss, nats/byte |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 640 | 3.603 → 3.392 | 1.0605× | 4/4 | 646.9 → 620.3 | -2.84% | 2.36705 → 2.36715 |
| 1,280 | 6.392 → 6.133 | 1.0455× | 4/4 | 1,219.2 → 1,168.4 | -4.03% | 1.85107 → 1.84215 |

Every run updates all 7,626,880 parameters of a separate byte decoder from a new initialization through a reloaded checkpoint. D runs the v2.4 pipeline. E batches validation, combines transfers and changes checkpoint loading. The optimizer, update graph, examples and validation schedule stay fixed. Reported speed ratios are medians of four paired D/E times at each budget. Energy changes use the same pairs. These are complete run times. They cannot isolate gradient compute or predict the cost of training Qwen3-8B.

Across eight pairs, 2 had identical final weight digests, 2 had identical optimizer moment digests and 2 had identical training loss traces. Both budgets met the final loss tolerance of +0.05 nats per byte. The largest paired increase was +0.0020893 nats per byte. Peak allocation rose from 295 to 627 MiB in the longer runs. All four longer pairs reached 2.0 nats per byte, with a median time ratio of 1.0248×.

The comparison covers one RTX 4070 Ti, six long review families and two rounds. It supports no claim about physical X288 silicon, MLPerf, Blackwell or Vera Rubin.

## Run the checks

Use Python 3.12 or 3.14 at the repository root. The offline audit requires no installed packages, model weights or GPU.

~~~sh
python -B -S audit.py --manifest
python -B -S release25/audit250.py
python -B -S -m unittest discover -s release25
~~~

The [local chat service](release25/serve25.py) now accepts up to 8,192 formatted input tokens. The [guide](release25/REPRODUCE.md) covers setup, GPU measurement, loopback HTTP calls and validation. The [training code](release25/training25.py) runs a separate experiment.

The two historical holdout and peer environments have outstanding GitHub dependency alerts. Their pinned requirements remain for provenance. Neither environment is required for the offline audit.

## v2.4.0 | Earlier measurements

[Release and downloads](https://github.com/LuxuriantTech/X288/releases/tag/v2.4.0) · [Engineering report](release24/X288-v2.4.0-EN.pdf) · [Interactive results](https://github.com/LuxuriantTech/X288/releases/download/v2.4.0/X288-v2.4.0-Demo.html) · [Evidence and methods](release24/README.md) · [Reproduce the measurements](release24/REPRODUCE.md)

### What changed from v2.3 to v2.4?

**Independent prompts.** For the 16 structured tasks at 2,048 input tokens, mean time to the first token changed from 466.39 to 463.48 ms (-0.62%). Throughput for the complete stream changed by -0.66% and board energy per generated token by -0.28%. Across eight code excerpts of the same length, first-token latency changed by -0.47%. The decoder is unchanged. At 2,048 tokens the paired 95% interval for the structured tasks runs from -2.35% to +0.90%. The interval includes zero, and the result changes sign when the three largest savings are removed. A general speedup at this length is unproven.

**Longer code reviews.** Across six multi-file tasks, full-stream throughput fell by 2.83% at 4,096 tokens and rose by 0.35% at 8,192. Neither length showed a consistent first-token improvement across tasks. These tests run the engine directly. The chat API accepts up to 2,048 input tokens.

**Repeated documents.** Four questions per file gave a 75% hit rate. With a private 648 MiB buffer, average first-token latency changed by -42.67% and complete-stream throughput by +24.10%, including the first request for each file. Board energy per output token changed by -18.45%. Each new question still generates an answer from scratch.

**Full training.** All 7,626,880 parameters of a separate byte-level decoder trained from scratch. Median paired speed improved by 1.73% at 640 updates and 2.13% at 1,280. Board energy fell by 4.17% and 3.15%, respectively. All eight pairs met the final validation loss tolerance of +0.05 nats per byte.

All 752 timed responses across the new inference experiments matched their scalar controls on the same Qwen3-8B 4-bit weights. This checks token identity for the tested requests. It does not measure factual accuracy, 8B training or performance on Blackwell or Vera Rubin.

![First-token latency changes by length. Open dots indicate intervals including zero.](release24/first-token.svg)

### Run v2.4

Run these checks at the repository root with Python 3.12 or 3.14. Both work offline without weights, PyTorch or a GPU.

~~~sh
python -B -S audit.py --manifest
python -B -S release24/audit240.py
~~~

For inference, follow the [v2.4 setup and chat guide](release24/REPRODUCE.md). The new [local API](release24/serve24.py) uses the independent prompt path. The [document cache](release24/DOCUMENTS.md) is a separate single-session experiment. The [training code](release24/TRAINING.md) includes paired baselines, checkpoints and held-out losses.

### Did v2.3 gains carry over in the v2.4 study?

The original 12.41% decode gain concerned **v2.3 versus the v2.2 W4 policy** on 64 short prompts. In the new quiet-start repeat at 2,048 tokens, that comparison yielded +4.53% for structured inputs, +5.49% for code and +2.82% with alternating arms per request. The [length-by-length table](release24/README.md#repeating-the-earlier-comparison) keeps that question separate from the new prefill results.

## Earlier studies and releases

### Initial study • Longer prompts and full training


**Does the 12.41% decode gain hold on longer prompts?** On the same RTX 4070 Ti, v2.3 gained 11.74% at 128 input tokens and 6.28% at 512 on 16 paired tasks. At 2,048 tokens the main estimate was −0.32%, with a paired interval spanning zero. At the same length, alternating the methods on each request gave +3.13%, and a separate test on eight code excerpts gave +7.53%. A game shared the GPU.

We also trained all 7,626,880 parameters of a separate byte-level decoder from scratch. Switching to scaled dot-product attention and fused AdamW produced a 1.37× median speed ratio for complete runs over four paired seeds.

[Read the study](studies/context24/README.md) · [English PDF](studies/context24/X288-Context-and-Training-EN.pdf) · [Offline explorer](studies/context24/dashboard.html) · [Audit the evidence](studies/context24/REPRODUCE.md)

The [v2.3.0 tag](https://github.com/LuxuriantTech/X288/tree/v2.3.0) retains the original release. The results below describe that earlier campaign.

## What actually ran?

| Question | Execution | Evidence |
| --- | --- | --- |
| How fast is the software? | CUDA on a physical RTX 4070 Ti | Timings and GPU energy counter readings |
| Does the logic choose the right tokens? | CPU simulation using Icarus Verilog | 153,883 passing selection and stopping comparisons |
| How fast would a physical X288 processor be? | No fabricated chip exists | Frequency, board power, cost and throughput remain unknown |

With Python and Icarus Verilog installed, [simulate the selector](hardware/README.md) on a CPU without downloading weights or installing CUDA.

~~~sh
python -B -S -m rtl.check_stop23 --out ../x288-stop-check.json
~~~

The block is supplied with predictions. It selects a contiguous prefix and includes the first correction. It stops at an end marker or budget. The [replay](rtl/check_stop23.py) covers 7,767 recorded decisions across four model sizes. A separate [Yosys proof](rtl/prove_stop23.sv) checks the block against an independent combinational rule for all binary inputs. The simulation covers this part of inference only. The standard-library checks below also work without a GPU or HDL tools.

## Main result

On a GeForce RTX 4070 Ti, Qwen3-8B reached **91.08 decode tokens/s** at **3.2375 GPU joules per output token**. The baseline uses the v2.2 controller ported to the same short-prompt W4 path. Both methods use W4 transformer layers, W8 vocabulary matrices and K16/V8 attention storage. The original v2.2 server supported only the three W12 models.

| Qwen3 | Cases × rounds | v2.2 ID/s | v2.3 ID/s | Speed | v2.2 J/ID | v2.3 J/ID | Energy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8B W4 | 64 × 3 | 81.02 | 91.08 | **+12.41%** | 3.7268 | 3.2375 | **-13.13%** |
| 0.6B W12 | 128 × 4 | 421.72 | 464.45 | **+10.13%** | 0.5013 | 0.4544 | **-9.36%** |
| 1.7B W12 | 32 × 2 | 181.36 | 193.96 | **+6.95%** | 1.2118 | 1.0970 | **-9.47%** |
| 4B W12 | 32 × 2 | 75.73 | 86.64 | **+14.41%** | 2.8948 | 2.5598 | **-11.57%** |

The main study covers 2,880 timed responses on 128 new English prompts. All timed outputs matched the same-precision scalar IDs. Each model sees the same prompts across methods. The larger models use overlapping subsets of the 128 prompts. Rates exclude the first token. Energy covers the full warm request including prefill and generated end markers. CPU, system power and startup costs are outside the readings.

The 8B stream including prefill and final result reads went from 71.28 to 79.50 output IDs/s. Decode was faster on 61 of 64 prompts. The paired 95% bootstrap interval for the speed change was +9.95% to +14.86%. Removing the three prompts with the largest time savings left a change of **+10.91%**. The three paired energy changes were -16.49%, -9.93%, -12.96%. Background activity is included in board readings.

The earlier v1 controller is another control for 0.6B. Relative to v1 on these same prompts, v2.3 changed decode speed by +25.55% and GPU energy per token by -22.04%. Compare within each row. Earlier releases used different workloads and ran at different times.

### What changes with a longer answer?

Only 4/64 ordinary 8B replies reached an end marker within 48 IDs. A separate [256-token follow-up](long23.py) reran the first four prompts per category, with two rotations. Natural stops changed from 1/12 to 11/12. The v2.3 path reached 80.61 decode IDs/s and 3.3874 J/ID, a change of +7.55% in speed and -10.63% in energy. All 48 timed outputs matched scalar W4. This exploratory check reuses questions and is separate from the main comparison.

## How it works

1. **Draft from context.** [Draft23](docs/DRAFT23.md) uses up to three accepted token IDs to look up seven guesses. It keeps strong local copies and can replace a one-token match only when support is sufficient. The 29,101 rows come from 592 earlier generations. Keep the five archived training records in place.
2. **Verify on the GPU.** The [W4 projection](docs/PROJECT23.md) shares aligned loads across candidate positions. A matching prefix and the first correction are committed. The v2.2 width rule stays fixed. On 8B, the draft alone reduced decode dispatches per round from 2,177 to 1,992. It delivered 90.72 IDs/s on the original kernels. Most of the speed change came from the proposals.
3. **Reuse prefill weights.** The [planner](cache23.py) admits whole restored matrices up to 1 GiB and reserves 2 GiB of reported free memory when deciding how much to cache. The 8B run used 1,008 MiB extra. Choose `--policy draft` for the same proposals without this allocation.

The default serving policy is `nova`. The [measurement protocol](docs/EXPERIMENT23.md) defines each control. [Raw records](results/) include token IDs, traces, temperatures, energy endpoints and timings. The [machine-readable summary](results/summary-2.3.json) drives the dashboard and report.

## Answer quality

The ordinary chat score requires the integer alone and a stop marker within 48 IDs. A verbal explanation or truncation fails even if the correct number appears. [Coach22](docs/COACH22.md) uses a separate prompt and restricted arithmetic evaluator. It receives the same questions and a separate 48-ID allowance. Invalid or truncated expressions count as misses.

| Qwen3 | Questions | Raw correct | Assisted correct | Rejected | Gained | Lost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.6B | 64 | 0 | 31 | 8 | 31 | 0 |
| 1.7B | 16 | 0 | 12 | 0 | 12 | 0 |
| 4B | 16 | 0 | 15 | 1 | 15 | 0 |
| 8B | 32 | 0 | 26 | 2 | 26 | 0 |

The assisted score measures the combined model and calculator. Its extra prompt cost is outside ordinary chat timings. Token parity alone says nothing about whether a coding or conversation answer is useful.

## Earlier releases

[The v2.2 release](https://github.com/LuxuriantTech/X288/releases/tag/v2.2.0) introduced the transition prior and the calculator prompt. The [archived v2.2 distribution](https://github.com/LuxuriantTech/X288/releases/download/v2.3.0/X288-v2.2.0-Archive.zip) preserves its original report, code, dashboard and results.

[The v2.1 study](https://github.com/LuxuriantTech/X288/releases/tag/v2.1.0) introduced shared decode graphs and a separate calculator option. [The v2.0 study](https://github.com/LuxuriantTech/X288/releases/tag/v2.0.0) covers additional 8B W4, retrieval and independent llama.cpp and ExLlamaV3 measurements. The original measurements remain auditable. Use the matched rows above for direct comparisons.


## Run the checks

From the repository root, CPython 3.12 or newer can check the recorded evidence without a GPU, network or third-party packages.

~~~sh
python -B -S audit.py --manifest
python -B -S -m unittest -v test_serve test_evidence test_probes test_challenges test_controller test_math_mode test_math_audit test_bank test_release21 test_coach22 test_holdout22 test_score22 test_trace22 test_width22 test_campaign22 test_holdout23 test_trace23 test_draft23 test_project23 test_campaign23
python -B -S peers/exllama/verify.py
~~~

Open [dashboard.html](dashboard.html) locally to compare measured results offline. After setting up the [isolated GPU environment](REPRODUCE.md), run the local demo with the 8B model.

~~~powershell
$env:X288_SIZE = '8B'
& $py serve.py --model-dir "$weights\8B" --port 8288
~~~

Open the address printed by the server. It binds to 127.0.0.1 and implements a [greedy, non-streaming subset of the OpenAI chat format](docs/API.md). It serves one checkpoint at a time. Set the size and model directory together. Stop it with Ctrl+C. The source archive includes no weights or proprietary runtime binaries.

## Repository map

| Area | Start here |
|---|---|
| GPU engine | [Shape profiles](shape.py), [weight loader](model/profiles.py), [execution](engine.py), [W4 kernels](project23.cu), [verification](verify23.cu) |
| Policy and experiments | [Candidate table](draft23.py), [controller](width22.py), [chat stop rule](live.py), [questions](holdout23.py), [auditor](audit23.py) |
| Hardware | [SystemVerilog and KiCad index](hardware/README.md), [simulation inputs](rtl/), [P06 engineering reference](hardware/p06/X288-Engineering-Reference-EN.pdf) |
| Earlier work | [v2.1.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.1.0-Archive.zip), [v2.0.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.0.0-Archive.zip), [Complete v1.0.0 archive, including retired files](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v1.0.0-Archive.zip), [original release](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0) |
| Contributing | [Evidence requirements](CONTRIBUTING.md), [release notes](CHANGELOG.md) |

> **Hardware warning.** The v1 logic was simulated separately. The P06 board remains unqualified. Do not fabricate, connect or energize it. There is no physical X288 processor, comparable Blackwell or Vera Rubin system test, MLPerf 405B result, measured rack budget or validated procurement saving.

The original software and SystemVerilog RTL use [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for scope and exclusions. See the [method notes](docs/METHODS.md) for model and algorithm attribution.
