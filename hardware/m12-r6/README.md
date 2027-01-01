# X288 M12 R6 | From 8 to 256 simulated cores

[14-page design review](X288-M12-R6-EN.pdf) · [Interactive results](https://github.com/LuxuriantTech/X288/releases/download/m12-r6/Explore-M12-R6.html) · [Open the notebook in Colab](https://colab.research.google.com/github/LuxuriantTech/X288/blob/m12-r6/hardware/m12-r6/X288-M12-R6-Colab.ipynb) · [Release files](https://github.com/LuxuriantTech/X288/releases/tag/m12-r6)

We connected 32 eight-core islands and ran them together in a Verilog simulator. The clearest optimization came from the host interface. When eight rows use one input vector, sending the vector once saves **37.88% of all cycles in a two-tile RTL test**, including writes and readback. The arithmetic results stay the same.

**Google Colab supplied an NVIDIA A100-SXM4-40GB on all three G4 requests.** The CUDA simulator, full classifier training and Qwen3 inference ran on the A100. We used Icarus locally for RTL. No G4 measurements are reported. The five language models ran directly in PyTorch. R6 has no physical chip, external memory controller or full transformer implementation.

![Host path, 32 islands, mixed cores, bank arbitration and memory capacity](architecture.svg)

## What ran where?

| Experiment | Work performed | What the result means |
| --- | --- | --- |
| [Fabric](rtl/README.md) | 8, 24, 64 and 256 cores in Icarus | All 256 cores held work together. At most 64 accepted an arithmetic operation on one edge in this test. |
| [Projections](sim/README.md) | 54 CUDA simulations spanning 8 to 256 cores | All 89,856 output comparisons matched the scalar reference. These counts model resident bank traffic. |
| [Matched tiles](bridge/README.md) | 48 RTL tiles, 384 partial sums checked | Input sharing removes 448 host writes per pair of tiles. |
| [Full training](training/README.md) | Eight GPU runs, two widths, two seeds and two precision modes | The best run classified 1,746 of 1,797 held-out digits. BF16 took longer in all four pairs. |
| [Inference](inference/README.md) | Qwen3 from 0.6B to 14B, 60 measured generations | All three greedy repetitions agreed for each of the 20 model and prompt pairs. |

## Which design change matters?

At fixed projection size, the simplified bank model gives a 32× cycle ratio from 8 to 256 cores on the balanced shapes. The 896-output case gives 28× because half the cores finish one row earlier. The model omits staging, arithmetic latency and external transfers. These ratios cannot predict application speed.

The [RTL cross-check](bridge/results.json) includes the host commands for two tiles on one island. With private inputs at pitch eight, changing the bank selector to XOR reduces the issue-to-fence interval from 1,082 to 714 cycles. That saves only 5.86% once loading and readback are included. A different optimization works with the existing low-bit selector.

| Unit lane pitch, low-bit banks | Private inputs | Shared input |
| --- | ---: | ---: |
| Host writes | 5,120 cycles | 2,880 cycles |
| Descriptors through fence | 714 cycles | 714 cycles |
| Host readback | 80 cycles | 80 cycles |
| **Elapsed** | **5,914 cycles** | **3,674 cycles** |

These numbers hold for the two-tile subset of all three projections. Reuse requires identical read-only activations. Independent prompts can require different inputs. The next experiment should measure a burst interface and overlap staging with execution on multiple islands.

## Five models on the Colab A100

| Qwen3 BF16 | First token, median | Decode tokens/s | PyTorch peak GiB | Strict answers |
| --- | ---: | ---: | ---: | ---: |
| [0.6B](inference/qwen3-0.6B.json) | 37.53 ms | 28.11 | 1.40 | 0/4 |
| [1.7B](inference/qwen3-1.7B.json) | 37.28 ms | 28.63 | 3.55 | 2/4 |
| [4B](inference/qwen3-4B.json) | 49.27 ms | 21.11 | 8.01 | 2/4 |
| [8B](inference/qwen3-8B.json) | 49.25 ms | 21.35 | 15.77 | 4/4 |
| [14B](inference/qwen3-14B.json) | 55.01 ms | 18.86 | 28.13 | 3/4 |

The four prompts contain 45, 75, 56 and 2,131 tokens. The 14B model returned `Yes.` where the prompt required `yes`. The 8B and 14B models both retrieved the correct four-digit code from 160 records. Four requests cannot rank model quality. The 32B checkpoint would require 61.02 GiB for BF16 weights alone. Its code path is provided and unmeasured.

Training uses two dense classifiers, with 26,122 and 4,349,962 parameters, on UCI Optdigits. Each run updates every layer for 300 AdamW steps. See [training results](training/results.json) for the initial and final losses, held-out counts, changes to each parameter tensor, timings and memory. No Qwen3 model was trained.

## Reproduce the checks

Use a fresh extraction and Python 3.11 or newer. The first command checks the archive and recomputes deterministic evidence without a GPU or network. The optional live tests require Icarus Verilog and vvp. The full command includes 64 and 256 cores and can take several minutes.

~~~sh
python3 -B -S audit.py
python3 -B -S audit.py --rtl
python3 -B -S audit.py --full
~~~

For a new device run, open the [output-free notebook](X288-M12-R6-Colab.ipynb). Review the selected sizes and hardware before executing. Colab consumes compute units. The A100 path skips 32B. The G4 path includes it if sufficient disk space is available. The program fetches pinned public files, checks digests and keeps weights in temporary storage. Save the ZIP and disconnect the runtime. No Drive mount or token is needed. The last optional cell also prints a Base64 backup. The published notebook adds progress summaries and a recovery cell around the three measured scripts. Their SHA-256 digests match [host.json](host.json).

[SHA256SUMS](SHA256SUMS) covers the release contents. The offline checks verify the captured numbers and source hashes. They cannot authenticate the original host or remeasure elapsed time. The [report](report.py) uses ReportLab 4.4.10 and the included fonts. The [explorer](viewer.py) and [notebook](colab.py) rebuild with the standard library. See [NOTICE](NOTICE) and [LICENSE](LICENSE) for terms and attribution.

This hardware prerelease does not change the v2.5.0 software baseline. No 2 nm timing, 576 GB HBM, energy per token, rack power, cost comparison, MLPerf 405B or advantage over an NVIDIA system has been demonstrated.
