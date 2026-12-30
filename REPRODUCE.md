# Reproduce X288 v2.3.0

## Verify the published evidence offline

Start in the original release root in PowerShell 7.4 or newer with 64-bit CPython 3.14.11 on PATH. Use a fresh extraction with the original line endings. These checks use the standard library only. They validate saved evidence without running inference.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
python -B -S audit.py --manifest
python -B -S -m unittest -v test_serve test_evidence test_probes test_challenges test_controller test_math_mode test_math_audit test_bank test_release21 test_coach22 test_holdout22 test_score22 test_trace22 test_width22 test_campaign22 test_holdout23 test_trace23 test_draft23 test_project23 test_campaign23
python -B -S peers/exllama/verify.py
```

## Simulate the stop selector without a GPU

The [CPU simulation](hardware/README.md) needs Python, Icarus Verilog 13.0 and vvp. The optional synthesis step uses Yosys 0.72. All four saved model traces are included. Run from a fresh release and write outside it.

```powershell
python -B -S -m rtl.check_stop23 --out ../x288-stop-check.json
python -B -S -m rtl.check_stop23 --synth --out ../x288-stop-synth.json
```

This checks a selection circuit with predictions supplied as inputs. The following sections require a physical NVIDIA GPU to run inference again and obtain new energy measurements.

## Prepare an isolated run

Keep the original tree intact. The commands below create a new sibling directory, stop if it already exists and overwrite result files **only in the copy**. Keep the same PowerShell session for all sections. The reference system used Windows x64, one NVIDIA GeForce RTX 4070 Ti (12 GB) and driver 621.47. NVML must report one GPU and support the cumulative energy counter. Close other GPU workloads and run each command sequentially.

```powershell
$run = (New-Item -ItemType Directory -Path ..\X288-rerun).FullName
Copy-Item -LiteralPath (Get-Location).Path -Destination "$run\source" -Recurse
Set-Location "$run\source"
python -B -S -c "import sys; assert sys.version_info[:3] == (3,14,11) and sys.maxsize > 2**32"
python -m venv "$run\env"
$py = "$run\env\Scripts\python.exe"
& $py -m pip install --only-binary=:all: -r requirements.txt
& $py -m pip check
$weights = "$run\weights"
```

[requirements.txt](requirements.txt) pins the direct dependencies including NVRTC, CUDA runtime, cuBLAS and cuDNN. Start with X288_NVRTC unset so the wheel supplies NVRTC. For offline installation, on a connected machine with matching Windows and Python run `python -m pip download --only-binary=:all: -r requirements.txt -d ..\wheels`. Transfer that directory and replace the install line with `& $py -m pip install --no-index --find-links ..\wheels -r requirements.txt` using the transferred location.

## Retrieve the four checkpoints

Allow about 30.1 GB for model assets alone, plus room for packages, peer engines and caches. Use an NTFS destination for atomic hard-link creation. The first command also runs the 0.6B CPU self-check. [model/qwen.py](model/qwen.py) and [model/profiles.json](model/profiles.json) pin the official Qwen revisions, byte counts and SHA-256 values. No remote model code runs.

```powershell
& $py -m model.qwen --model-dir "$weights\0.6B" --download
foreach ($size in '1.7B','4B','8B') {
    & $py -B -S -m model.fetch --size $size --model-dir "$weights\$size"
}
```

For pre-staged weights omit `--download` and append `--verify-only` to the fetch command. A mismatch stops the run. Preserve any suspect file for inspection and choose a clean destination. Rerunning the fetcher reuses verified files and restarts incomplete assets.

## Measure v2.3

Use a fresh extraction. Keep the five archived training records identified in [Draft23](docs/DRAFT23.md) byte-for-byte intact. The verifier checks the hashes before using them. Run one process at a time. The 8B checkpoint takes longer to verify and pack. It uses W4 layers with an 8-bit vocabulary head and embedding. Other models use W12. The bench reserves up to 1 GiB for immutable prefill matrices when headroom permits.

```powershell
foreach ($size in '8B','0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    & $py -B -u campaign23.py --model-dir "$weights\$size" --out "results/traffic23-$size.json"
}
& $py -B tokens23.py "$weights\0.6B\tokenizer.json"
$env:X288_SIZE = '8B'
& $py -B probe_project23.py --out results/project23.json
```

A completed rotation is saved to a separate partial record. The final JSON appears only after the untimed calculator check. Check the [protocol](docs/EXPERIMENT23.md) before comparing runs. The benchmark excludes cold startup and tokenization. A scalar mismatch aborts the experiment.

For the 0.6B HTTP checks, start [the service](docs/API.md) with the matching checkpoint and `--policy nova`. From another shell in the copy, run the probe. Stop that service before starting the follow-up.

```powershell
python -B -S probe21.py --size 0.6B --out results/api23-0.6B.json
```

The 8B follow-up starts its own loopback server on an ephemeral port. It performs six HTTP checks, closes the socket and reuses the loaded weights to compare the two controllers at 256 tokens.

```powershell
$env:X288_SIZE = '8B'
& $py -B -u long23.py --model-dir "$weights\8B" --out results/long23-8B.json --api-out results/api23-8B.json
python -B -S audit23.py
```

The last command prints the rerun metrics. The historical release manifest and embedded dashboard verify the original distribution. Keep any regenerated evidence separate. To rebuild the original PDF, use `python -B docs/report.py` in a separate environment with ReportLab installed and the published summary in place.

## Reproduce the retained v2.2 measurements

Use a separate copy for older experiments. Regenerating a training record changes its digest even when all token IDs match. The [v2.2.0 archive](https://github.com/LuxuriantTech/X288/releases/download/v2.3.0/X288-v2.2.0-Archive.zip) includes the original sources.

In the isolated copy run one model at a time. This study needs only the three W12 checkpoints. Leave all older evidence in place. The transition table is fixed before the new runs, and the offline tests reconstruct it from the included historical v2.0 outputs.

```powershell
foreach ($size in '0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    & $py arith22.py --model-dir "$weights\$size" --out "results/arith22-$size.json"
    & $py -B -S score22.py "results/arith22-$size.json"
}
foreach ($size in '0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    & $py campaign22.py --model-dir "$weights\$size" --out "results/traffic22-$size.json"
}
$env:X288_SIZE = '0.6B'
& $py cross22.py --model-dir "$weights\0.6B" --out results/vector22-0.6B.json
& $py tokens22.py "$weights\0.6B\tokenizer.json"
```

The two transfer runs call [cross22.py](cross22.py) after saving their timed windows. This reuses the loaded weights. To repeat only the cross-check, set `X288_SIZE` and run the same standalone command with the matching checkpoint and output name. During a campaign a .partial file records completed rotations. A successful rerun removes that temporary file. An interrupted or stale record cannot stand in for a complete run.

For a new API record, start the 0.6B service using the [API instructions](docs/API.md) with `--policy vector`. While the process runs, execute `python -B -S probe21.py --port 8288 --out results/api-2.2.json` in the copy from another shell. This intentionally uses the same client and checks as v2.1. Then run `python -B -S probe22.py --port 8288 --out results/api-math22.json` against the same service for 64 single-user calls. Stop the service and run `python -B -S audit22.py`. The [measurement protocol](docs/EXPERIMENT22.md) explains the timing boundaries and controls.

## Reproduce the retained v2.1 measurements

Run these commands sequentially in the isolated copy. The fresh W12 workload needs the 0.6B, 1.7B and 4B profiles only. The 8B checkpoint is used in the historical W4 study below. All three W12 tokenizers have identical bytes. Each model process verifies its own files.

```powershell
foreach ($size in '0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    & $py math_bench.py --model-dir "$weights\$size" --out "results/math-$size.json"
    & $py -B -S math_audit.py "results/math-$size.json"
}
$env:X288_SIZE = '0.6B'
& $py speed_bench.py --model-dir "$weights\0.6B" --out results/speed-2.1.json
& $py serving_bench.py --model-dir "$weights\0.6B" --out results/serving-2.1.json
& $py tokens21.py "$weights\0.6B\tokenizer.json"
```

The [performance protocol](docs/PERFORMANCE.md) defines the four timed methods, scalar control and cold measurements. The [math protocol](docs/MATH.md) specifies how to score a failed expression. To reproduce the historical API record, use the [archived v2.1 distribution](https://github.com/LuxuriantTech/X288/releases/download/v2.2.0/X288-v2.1.0-Archive.zip) with its original calculator prompt and policy. Run `python -B -S audit21.py` for the newly computed summary.

## Reproduce the retained v2.0 measurements

Each process reads X288_SIZE at import time. Change it with the checkpoint directory. Scale uses 12 fixed prefixes and a 32-token horizon. Retrieval has its own fixed cases and takes no trial count. The 8B run uses W4 because W12 exceeds the reference board budget.

```powershell
$env:X288_SIZE = '0.6B'
& $py scale.py --model-dir "$weights\0.6B" --bits 12 --trials 3 --out results/0.6B-w12.json
& $py scale.py --model-dir "$weights\0.6B" --bits 4 --trials 3 --out results/0.6B-w4.json
& $py retrieval.py --model-dir "$weights\0.6B" --bits 12 --out results/find-0.6B-w12.json
& $py requests_bench.py --model-dir "$weights\0.6B" --out results/live.json
& $py integer_probe.py --model-dir "$weights\0.6B" --out results/integers.json
& $py transfer.py --model-dir "$weights\0.6B" --out results/transfer-0.6B.json
& $py instruction.py --model-dir "$weights\0.6B" --out results/instruction-0.6B.json

$env:X288_SIZE = '1.7B'
& $py scale.py --model-dir "$weights\1.7B" --bits 12 --trials 3 --out results/1.7B-w12.json
& $py retrieval.py --model-dir "$weights\1.7B" --bits 12 --out results/find-1.7B-w12.json
& $py transfer.py --model-dir "$weights\1.7B" --out results/transfer-1.7B.json
& $py instruction.py --model-dir "$weights\1.7B" --out results/instruction-1.7B.json

$env:X288_SIZE = '4B'
& $py scale.py --model-dir "$weights\4B" --bits 12 --trials 2 --out results/4B-w12.json
& $py retrieval.py --model-dir "$weights\4B" --bits 12 --out results/find-4B-w12.json
& $py transfer.py --model-dir "$weights\4B" --out results/transfer-4B.json
& $py instruction.py --model-dir "$weights\4B" --out results/instruction-4B.json

$env:X288_SIZE = '8B'
& $py scale.py --model-dir "$weights\8B" --bits 4 --trials 1 --out results/8B-w4.json
& $py retrieval.py --model-dir "$weights\8B" --bits 4 --out results/find-8B-w4.json
Remove-Item Env:X288_SIZE
```

## Compare independent engines

Use the [official llama.cpp b13368 Windows CUDA 12.4 archives](https://github.com/ggml-org/llama.cpp/releases/tag/b13368) and [Qwen Q8_0 GGUF](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/tree/23749fefcc72300e3a2ad315e1317431b06b590a). The following block checks both archives and the model before extraction or execution. The benchmark starts a temporary server on loopback, checks full GPU offload and terminates the child. It measures local HTTP requests including prefill.

```powershell
$bin = (New-Item -ItemType Directory -Path "$run\llama").FullName
$release = 'https://github.com/ggml-org/llama.cpp/releases/download/b13368'
$repo = 'https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a'
$gguf = 'Qwen3-0.6B-Q8_0.gguf'
$assets = @{
    'cudart-llama-bin-win-cuda-12.4-x64.zip' = '8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6'
    'llama-b13368-bin-win-cuda-12.4-x64.zip' = '3295675782a69300436556f588fc56c3bd09200c6c9a259aca1114c0bcd56654'
    $gguf = '9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031'
}
foreach ($name in $assets.Keys) {
    $base = if ($name -eq $gguf) { $repo } else { $release }
    Invoke-WebRequest "$base/$name" -OutFile "$run\$name"
    if ((Get-FileHash "$run\$name" -Algorithm SHA256).Hash -ne $assets[$name]) { throw "Invalid $name" }
}
foreach ($name in $assets.Keys) {
    if ($name -like '*.zip') { Expand-Archive -LiteralPath "$run\$name" -DestinationPath $bin }
}
& $py -B -S peers/llama.py --exe "$bin\llama-server.exe" --gguf "$run\$gguf" --out peers/llama.json
```

For ExLlamaV3 set `$env:QWEN3_MODEL = "$weights\0.6B"`, run `Push-Location peers/exllama` and follow the [separate Python 3.12.13 instructions](peers/exllama/README.md#reproduce). After verification run `Copy-Item exllama-rerun.json results.json` in the copy, then `Pop-Location`. The two peers use different weight formats and timing boundaries. Compare request rates with those differences in mind.

## Inspect the rerun

From the copied source root run the auditors for the experiments performed in that copy.

```powershell
python -B -S audit23.py
python -B -S audit22.py
python -B -S audit21.py
python -B -S -c "import audit; print(audit.build())"
```

This recomputes metrics from the files currently present. Any skipped run still contributes its original data if that file is read. Keep the historical v1 timings, tuning data and holdout references unchanged. New measurements will normally differ from the published summary, dashboard and checksums. Reserve the manifest check for the untouched release. Record the GPU, driver, runtime versions and any skipped steps with each comparison.
