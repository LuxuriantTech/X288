# X288 hardware studies

**No X288 silicon was fabricated.** A GeForce RTX 4070 Ti ran the software measurements. A CPU simulates selected digital blocks. The v2.3 experiment adds a small end-of-sequence (EOS) selector to the earlier v1 fixed-horizon logic. No complete accelerator, board or data center is simulated here.

| Component | Available evidence | What remains |
|---|---|---|
| [Stop-aware selector](../rtl/x288_stop_commit.sv) | [v2.3 CPU simulation and generic synthesis](../results/commit23.json) | Clocked interface, physical mapping, integration and silicon tests |
| [Commit controller](../rtl/x288_commit.sv) | [8,604 Icarus comparisons](../results/commit.json) and generic Yosys synthesis | Registered interface, timing closure, integration with the cache and scheduler |
| [W12 reader](../rtl/x288_w12.sv) | [4,096 codes, nine tag faults and 282 sampled tiles](../results/rtl.json) | Controller, physical memory interface, timing constraints and power measurements |
| [Exploratory blocks](blocks/README.md) | 46 SystemVerilog files, one header and 58 selected elaborations | Functional verification, full dimensions and system integration |
| [P06 carrier](p06/README.md) | [31-page design reference](p06/X288-Engineering-Reference-EN.pdf), [editable schematic](p06/X288.kicad_sch), [board layout](p06/X288.kicad_pcb) and [earlier checks](p06/active-checks.json) | Approved component and package data, power-path design, mechanical review, cooling, signal integrity and laboratory tests |

## Read the board status before opening the design

**Do not manufacture, connect or energize P06.** The connector candidate has a different contact count, the regulator conflicts with the height allocation and the input protection is unresolved. The 48 V entry, PCIe channel and high-bandwidth memory interface have no hardware qualification. The schematic uses conceptual functions for unavailable silicon. The existing electrical and layout checks only verify consistency against that model.

Use [the P06 instructions](p06/README.md) in a disposable copy if running the KiCad checks. The archived design has its own checksum manifest. It predates the v1 commit verifier. No foundry, process node, rack cost or performance has been established by the CAD files.

## What a test without a GPU can show

Run the following command on a CPU with Python and Icarus Verilog 13.0, including vvp, on PATH. It needs no model weights, CUDA installation or GPU. Add `--synth` to repeat the published generic Yosys 0.72 synthesis.

```powershell
python -B -S -m rtl.check_stop23 --out ../x288-stop-check.json
```

The [test driver](../rtl/check_stop23.py) varies all 128 match patterns, 15 positive saturated horizons, four legal widths and 19 end-marker arrangements. It adds 196 malformed controls. Both supported end markers are tried at every position. Tests also cover a missing marker, disabled stopping and priority between two markers. The new block includes the first correction, masks later predictions and reports an end only if that token was emitted.

A further replay uses the first ordinary `nova` window from each of the four models. The driver reconstructs guesses from accepted history and uses recorded emitted IDs as predictions. It places a dummy token in unobserved, rejected lanes. This tests selection given predictions. It cannot establish that the predictions are accurate or simulate the transformer, memory traffic or power system.

### Formal check of the selection rule

With `--synth`, Yosys also checks an [independent specification](../rtl/prove_stop23.sv) for every combination of defined binary inputs. The specification derives a mask from the legal widths, remaining budget and the requirement that every earlier prediction matched without an enabled stop. It compares all five outputs, including the masked non-emitted lanes. The implementation uses a different construction. It bounds the remaining horizon at the earliest enabled end marker and passes that bound to the existing commit unit.

The proof checks one combinational step. It assumes predictions are supplied in causal order and does not check the upstream model, clocks, timing, power, an FPGA implementation or a manufactured device. The testbench and simulator clock delays do not represent a target chip frequency.

The [saved record](../results/commit23.json) contains vector and source digests, counts and a generic cell breakdown. One hierarchy marker in the flattened design is recorded separately from 918 logic cells. The standard-library auditor rebuilds the vectors. A fresh simulation also needs Icarus. The cell count comes from flattened `synth -noabc` without any process library. Physical dimensions and frequency remain unknown.

## Earlier logic boundaries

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
