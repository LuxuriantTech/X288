# Reproduce the X288 v1.0 results

Start from the repository root. The release includes the raw results and reference records. All downloads, compilations and long GPU runs are optional. Keep new results in a sibling directory so the original release stays intact.

## 1. Audit without a GPU

Use CPython 3.12 or later. These commands need only the standard library.

~~~sh
python -B -S audit.py --manifest
python -B -S test_x288.py
~~~

The release check compares SHA-256 digests and file membership, reconstructs the suffix search and commit decisions, checks per-request ID hashes, verifies the CPU reference hashes, recomputes median times and rates and compares them with [the published summary](results/summary.json). The negative tests exercise altered timing, shapes, controls and outputs. A consistent record is evidence about the files. A numerical rerun is a separate check.

The outer ZIP hash is on the [release page](https://github.com/LuxuriantTech/X288/releases/tag/v1.0.0). Use **Get-FileHash -Algorithm SHA256** in PowerShell to check the downloaded project ZIP against that list. GitHub also creates automatic source archives with different ZIP bytes.

## 2. Prepare isolated dependencies

The measured configuration was 64-bit Windows, Python 3.14.11, NVIDIA driver 621.47 and one GeForce RTX 4070 Ti. The machine had 12 GB of device memory. The CUDA path uses GPU ordinal zero. The NVIDIA driver must already be installed. The code does not change clocks, fan settings or driver configuration. Linux and newer GPUs need independent verification.

In PowerShell, define the paths in the current shell. Use a fresh empty target directory for the GPU dependencies.

~~~powershell
$parent = Split-Path $PWD -Parent
$out = Join-Path $parent "x288-rerun"
$deps = Join-Path $parent "x288-gpu-deps"
$model = Join-Path $parent "qwen3-0.6b"
New-Item -ItemType Directory -Force -Path $out | Out-Null
$env:PYTHONPATH = $deps
$env:PYTHONUTF8 = "1"
$env:CUDA_CACHE_PATH = Join-Path $out "cuda-cache"
$env:OMP_NUM_THREADS = $env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = "1"
$env:RAYON_NUM_THREADS = "1"
$env:TOKENIZERS_PARALLELISM = "false"
~~~

The next two commands use the network. The first installs the pinned [GPU packages](requirements.txt) into one isolated directory. The second downloads missing assets from the pinned Qwen repository and runs a CPU self-check. Allow several GB of space. The checkpoint alone is 1,503,300,328 bytes.

~~~powershell
python -B -m pip --isolated install --only-binary=:all: --no-deps --no-compile --target $deps -r requirements.txt
python -B -S -m model.qwen --model-dir $model --download
~~~

Offline alternative. Use existing dependency directories or add **--no-index --find-links** followed by a local wheelhouse path to pip. Obtain the four original files **config.json**, **LICENSE**, **model.safetensors** and **tokenizer.json** from [the exact checkpoint](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca) and place them in the model directory. Omit **--download**. The loader verifies byte sizes and SHA-256 digests before loading. No model or binary library is included in this repository.

## 3. Run a prompt and check the GPU

~~~powershell
python -B -S generate.py --model-dir $model --route v1 --tokens 24 --prompt "What is the capital of Belgium? Reply with just the name of the city." --out "$out/demo.json"
python -B -S verify_gpu.py --model-dir $model --out "$out/verify_gpu.json"
python -B -S verify_wide.py --model-dir $model --out "$out/device_edges.json"
~~~

The default path is **v1**. It supports 4 to 16,384 input tokens after formatting and 1 to 512 output positions. Use **--raw** to bypass chat formatting, **--route w12kv8** for its one-token control or **--route dense** for dense FP16. **w4kv6** and **w4reuse** need at least 128 input tokens. Generated IDs include the full fixed horizon. The visible text stops at the first chat end marker. The returned trace records width, number of emitted tokens and matched suffix length. A width-one entry can summarize several consecutive scalar calls.

Device checks cover every W12 code, 81 projection configurations, range guards, 96 comparisons at partial output lengths, overlapping token histories, a four-token prompt, invalid IDs and expired cache ownership.

## 4. Recreate the timings

~~~powershell
foreach ($s in 10101,10102,10103) {
    python -B -S experiment.py --model-dir $model --seed $s --energy --out "$out/run-$s.json"
    if ($LASTEXITCODE) { throw "Run $s failed" }
}
python -B -S batch.py --model-dir $model --out "$out/batch.json"
python -B -S lookup.py --model-dir $model --out "$out/lookup.json"
~~~

Keep each seed in its own fresh process and run them sequentially. Energy attribution requires exactly one physical GPU visible to NVML and a working total energy counter. Omit **--energy** for timing-only reruns. This produces a partial set that the full energy audit will reject. The supplied launch geometry is fixed. The controls compute one token per step with the v0.9 W12/K16-V8 and W4/K8-V6 designs. At 23 input tokens the W4 control uses cuDNN attention because the K8 cache needs a longer calibration prefix.

| Test | Prompt / output tokens | Paths | Rounds per process | Timed requests over three processes |
|---|---|---:|---:|---:|
| 12 frozen passages | 256 / 32 | 4 | 3 | 432 |
| Repeated text, three lengths | 128, 1,024 and 4,096 / 65 | 4 | 5 | 180 |
| Repeated text, long | 16,384 / 65 | 4 | 3 | 36 |
| Public short convention | 23 / 128 | 3 | 5 | 45 |

Each trial starts with a prepared graph. The CPU clock covers prompt ID upload, prefill, decoding and the final control read. Explicit synchronization separates the phases. The verification path reads a 32-byte status record after each verified block. The scalar path queues steps without that per-block read. The decode clock includes these differences. Neither wall time nor decode time includes model loading, tokenization, first compilation, graph construction, text rendering or network queues.

For each case, take the median within each process and then the median of those three values. Divide the number of generated tokens after the first by decode time in seconds. For the frozen suite, divide 372 by the sum of the twelve median decode times. The request-inclusive rate uses 384 outputs and the sum of the complete request times. Randomized method order reduces systematic effects. Shared desktop activity and clock state remain uncontrolled.

The [independent B200 study](https://github.com/emmanuelalo52/Qwen3-0.6B-megakernel-on-Blackwell/blob/main/megakernel_dynamic/README.md) uses 23 prompt tokens, 128 forced outputs and a divisor of 150 including prompt work. The corresponding local measure is the median **sky** wall time in microseconds divided by 150. It cannot be directly compared with a steady decode rate. The [original script](https://github.com/emmanuelalo52/Qwen3-0.6B-megakernel-on-Blackwell/blob/main/megakernel_dynamic/test_dps.py) documents the external convention.

At the repeated 1,024-token prompt, a separate energy window covers 12 complete requests per path after warmup. There are 780 output tokens per window. Subtract the starting NVML reading from the ending reading, then divide by 780,000 for joules per output. Divide the same change in millijoules by 1,000 and the window duration in seconds for mean GPU watts. Report medians across the three windows. Do not extrapolate to rack power.

The batch test uses the first eight frozen inputs in file order. It times all eight streams grouped by 1, 2, 4 and 8. Five passes per group size and precision use disjoint cache state. Divide 248 by the median of five summed decode times in seconds. This measures grouped throughput with sequential prefills and no prompt lookup.

## 5. Verify the numerical work

Use a separate shell for the CPU environments. The [original oracle](oracle/README.md) recreates the private FP32 arrays and repeats the retrieval task. The [new frozen suite](holdout/README.md) independently generates 32 greedy IDs for each input using CPU-only Transformers. Both use the same local model. Then return to the GPU shell.

~~~powershell
$reference = Join-Path $parent "qwen-reference"
$env:PYTHONPATH = $deps
python -B -S fidelity.py --model-dir $model --oracle-dir $reference --out "$out/fidelity.json"
~~~

The fixed-input verifier checks SHA-256 for each original NPY before scoring. It compares all 151,936 logits per row at widths 2, 4 and 8 against the matching scalar GPU path, then runs free generation separately. The independent CPU reference array can differ between library builds. Treat any hash mismatch as a new baseline requiring review.

To review a full rerun, use a separate copy of the release and replace the specific files under results with the new files there. Run **python -B -S audit.py --write results/summary.json** in that copy, without the manifest option. This strict audit expects complete coverage, energy windows and exact control agreement. It is intentionally specific to this release and device. An alternative device, changed token history or altered compiler may require fresh reference records. Preserve the original evidence.

## 6. Check the hardware studies and PDF

Use Icarus Verilog and vvp for simulation and Yosys or yowasp-yosys for generic synthesis. Recorded versions were Icarus 13.0 and Yosys 0.72. The two synthesized modules use **synth -noabc**. Drop the synthesis flag to run the functional comparisons alone.

~~~powershell
python -B -S rtl/check_commit.py --synth --out "$out/commit.json"
python -B -S rtl/verify.py --synth --model-dir $model --out "$out/rtl.json"
python -B -S hardware/blocks/check.py
~~~

[Hardware scope](hardware/README.md) explains what these checks cover. The carrier is for study only. Do not fabricate or power it.

The report was built with CPython 3.12.16 and ReportLab 4.4.10 using the bundled fonts. From a disposable copy, run **python -B docs/report.py** in an environment containing ReportLab. The script reads the published summary and checks page bounds. Inspect the rendered PDF after changes. Review all narrative text and external references before adapting the paper to another run.
