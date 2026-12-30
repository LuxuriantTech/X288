# X288 hardware studies

These simulations cover the v1 fixed-horizon design. They do not test v2 live decoding, end-of-sequence (EOS) handling or application throughput. A GeForce GPU ran the CUDA measurements. No X288 silicon was fabricated.

| Component | Available evidence | What remains |
|---|---|---|
| [Commit controller](../rtl/x288_commit.sv) | [8,604 Icarus comparisons](../results/commit.json) and generic Yosys synthesis | Registered interface, timing closure, integration with the cache and scheduler |
| [W12 reader](../rtl/x288_w12.sv) | [4,096 codes, nine tag faults and 282 sampled tiles](../results/rtl.json) | Controller, physical memory interface, timing constraints and power measurements |
| [Exploratory blocks](blocks/README.md) | 46 SystemVerilog files, one header and 58 selected elaborations | Functional verification, full dimensions and system integration |
| [P06 carrier](p06/README.md) | [31-page design reference](p06/X288-Engineering-Reference-EN.pdf), [editable schematic](p06/X288.kicad_sch), [board layout](p06/X288.kicad_pcb) and [earlier checks](p06/active-checks.json) | Approved component and package data, power-path design, mechanical review, cooling, signal integrity and laboratory tests |

## Read the board status before opening the design

**Do not manufacture, connect or energize P06.** The connector candidate has a different contact count, the regulator conflicts with the height allocation and the input protection is unresolved. The 48 V entry, PCIe channel and high-bandwidth memory interface have no hardware qualification. The schematic uses conceptual functions for unavailable silicon. The existing electrical and layout checks only verify consistency against that model.

Use [the P06 instructions](p06/README.md) in a disposable copy if running the KiCad checks. The archived design has its own checksum manifest. It predates the v1 commit verifier. No foundry, process node, rack cost or performance has been established by the CAD files.

## Logic boundaries

The combinational controller compares seven 18-bit proposals with eight target predictions. Output is a contiguous valid mask, count and selected tokens. On the first mismatch it includes the target's replacement. Widths 1, 2, 4 and 8 are supported. The 4-bit remaining count is saturated at 15 before it enters the block. The testbench exhausts 128 match patterns for each legal width and positive horizon, rejects 196 malformed control combinations and replays 728 reconstructed blocks from the first v1 measurement process.

The controller consumes the target outputs supplied to it. It cannot verify the model or the cache. The test uses recorded emitted tokens and independently reconstructed proposals, with poison values in unobservable positions. It does not claim that every rejected logit was captured from the GPU. The [test driver](../rtl/check_commit.py) reads a [frozen fixture](../rtl/commit-v1.txt) so the simulator can run independently of the archived v1 software.

## Run the logic checks

From the repository root, put Icarus Verilog 13.0 (including vvp) and Yosys 0.72 or its YoWASP build on PATH. The full W12 test uses NumPy and the pinned 0.6B weights from [the setup guide](../REPRODUCE.md). Use that Python environment and set $model to the checkpoint directory. No GPU is required.

```powershell
$out = (New-Item -ItemType Directory -Path ..\x288-rtl-checks).FullName
python -B -S rtl/check_commit.py --synth --out "$out/commit.json"
python -B rtl/verify.py --synth --model-dir "$model" --out "$out/rtl.json"
python -B -S hardware/blocks/check.py
```

Omit both `--synth` flags for simulation alone. Omit `--model-dir "$model"` for a smaller synthetic W12 run without weights or NumPy. The archived reports include generic synthesis with `synth -noabc` and the full model sample. The 58 block checks elaborate selected configurations only.

### Fixture provenance

The fixture contains the last 728 rows emitted by the original v1 `rtl/check_commit.py` function `vectors(f)` using `results/run-10101.json` (SHA-256 `396da9b6b55320651655c120e49fd2ad1c3a276990f5ec278184445d8c7d278b`). Each row gives the verifier width, saturated remaining count, packed proposals, packed target predictions, expected commit count, packed output and error flag. Token fields are hexadecimal with 18 bits per ID and the earliest ID in the least significant bits. The complete 8,604-row input, including generated cases, has SHA-256 `6c639f021a364840cea095aa973ff69c0aa205407885d04de8d0468d8c06817d` with LF line endings. This fixture checks the controller against v1 decisions. Reconstructing the proposals from prefixes requires the original v1 archive.
