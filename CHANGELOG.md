# Release history

## v2.3.0 · 30 December 2026

- Added Qwen3-8B W4 chat with short prompts, an aligned verifier, a bounded prefill cache and the `nova` policy. The `draft` control isolates the [new proposal rule](docs/DRAFT23.md).
- On 64 matched 8B prompts over three rotations, decode speed changed by +12.41% and board joules per output ID by -13.13% against the v2.2 policy port. The [report](docs/X288-v2.3.0-EN.pdf) includes a separate 256-token check, exact output comparisons and limitations.
- Added a [four-model dashboard](dashboard.html), [fresh 128-prompt set](docs/HOLDOUT23.md), [8B API example](docs/API.md), independent CPU replay and device probes. No fabrication or rack result is claimed.
- Added a [SystemVerilog stop selector](rtl/x288_stop_commit.sv). CPU simulation passed 153,883 comparisons including 7,767 reconstructed decisions. Physical chip performance remains unknown.
- Preserved the [complete v2.2.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.3.0/X288-v2.2.0-Archive.zip), byte-identical to the previous distribution. SHA-256 `673721762c7bc4a722ae92df176db67444bf15c0235809577af7faab1aee6852`.

## v2.2.0 · 30 December 2026

- Added `vector`, `prior` and `width` policies. The new controller offers a learned continuation when a suffix cannot be copied. W12 projections can now read eight weights at a time using aligned CUDA loads.
- Measured decode speed and board energy together on a fresh set, with matched v1 and v2.1 controls and two larger-model checks. [Experiment design](docs/EXPERIMENT22.md) · [Engineering report](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.2.0-EN.pdf)
- Changed the optional arithmetic prompt and added bounded support for decimal literals and checked equalities. Compared the prompt and parser changes separately and checked complete v2.2 output sequences.
- Updated the API, [dashboard](dashboard.html), evidence checks and tests. The earlier prompts, benchmark inputs, code and hardware records remain available. The [full v2.1.0 archive](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.1.0-Archive.zip) preserves the prior 233 files with SHA-256 `af08b87428bb45ba8f041bdbf97f6d8bdb8a06dd019f82fc79b5af7badf13cb7`.

## v2.1.0 · 30 December 2026

- The default controller now uses committed IDs, prior copy success and suffix length. The previous v1, LiveWidth and scalar methods remain selectable. The W12 service reuses decode graphs and keeps up to eight prefill lengths.
- Added optional calculator-assisted chat, 64 new arithmetic questions, 64 new coding and conversation prompts and a [report](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.1.0-EN.pdf) with paired comparisons.
- The [interactive demo](dashboard.html) compares measured throughput, short and long energy windows, exact answers and rejections. View the [limitations](docs/PERFORMANCE.md) before interpreting the results.
- The [complete v2.0.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.1.0/X288-v2.0.0-Archive.zip) retains the previous report, its generator and the earlier dashboard, byte-identical to the original distribution. SHA-256 `c9906f4dc8450e4ce4ea898103c7605fb2af3189be54f22f495f332e602ba046`. The current branch retains prior measurements and hardware studies.

## v2.0.0 · 30 December 2026

This release replaces the single-checkpoint software study with a four-profile CUDA implementation and a local inference demonstration.

- The GPU kernels now handle different residual widths, feed-forward widths and grouped-query attention shapes. The 8B profile also supports an untied output head.
- Chat decoding stops at the first end marker even if later positions in a proposed block could have been accepted. The API defaults to the v1 controller because it won on the main workload.
- Two adaptive experiments, a 240-request study, 160 additional numeric variations, matched retrieval cases, energy windows and two external engine baselines are included. [Read the methods and limitations](docs/METHODS.md).
- [The interactive dashboard](dashboard.html) works offline. The optional [local API](docs/API.md) serves one W12 model at a time.
- The [hardware study](hardware/README.md) retains the source schematics, PCB, RTL and simulation inputs. It has no production approval.

### Where the previous files went

The [complete v1.0.0 ZIP](https://github.com/LuxuriantTech/X288/releases/download/v2.0.0/X288-v1.0.0-Archive.zip) keeps all 183 original files together. Its SHA-256 is `f22722d8b9297cdfcf0f7adc0cf72f9645d8f704d615279492150c4ea2ebac4f`. It is byte-identical to the earlier distribution. Extract it separately to reproduce the historical benchmark with its own scripts, dependencies and checksums.

The previous report generator, legacy command-line experiments, independent oracle, raw v1 timing logs and superseded tests are available there. The current branch retains the CPU controls, compact timing extracts and hardware inputs needed by v2. The source history remains reachable at [the original tag](https://github.com/LuxuriantTech/X288/tree/v1.0.0).

## v1.0.0 · 30 December 2026

[Original 0.6B release](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0) with the fixed-length CUDA verifier, CPU reference, hardware studies and earlier downloadable experiments.
