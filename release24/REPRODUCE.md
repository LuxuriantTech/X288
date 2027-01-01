# Verify or repeat X288 v2.4.0

The release measures software on one RTX 4070 Ti. The [v2.3 setup](../REPRODUCE.md) covers the separate 8B checkpoint and Windows inference interpreter. The [previous study](../studies/context24/README.md) freezes the original workload. Extract the archive in a fresh directory, or check out the tag without line-ending conversion. Run all commands from the repository root.

## Read the evidence without CUDA

Use CPython 3.12 or 3.14 and no installed packages. The first call checks the previous release evidence and current file manifest. The second audits the three independent workloads, shared documents, local API responses, earlier policies on the quiet GPU, training, the first-token figure and the interactive data.

```powershell
python -B -S audit.py --manifest
python -B -S release24/audit240.py
python -B -S -m unittest discover -s release24 -v
```

The CPU verifier reconstructs input membership, paired orders, committed tokens, elapsed time denominators and counter differences. It checks matching scalar references, captures, state fingerprints, checkpoint reload losses and data schedules. It cannot establish that a physical reading is authentic or independently rerun the model without its weights. Four optional tests need the runtime environments below.

## Set up the two interpreters

1. Follow [the release environment instructions](../REPRODUCE.md) through the 8B download or verification step. Set `$py` to that environment's Python and `$weights` to the parent directory of the verified `8B` subdirectory. The main measurement uses 64-bit CPython 3.14.11 and [pinned packages](../requirements.txt).
2. Set `$torch` to a separate 64-bit CPython 3.12 interpreter with PyTorch 2.10.0+cu128 and NumPy installed. Use one physical NVIDIA GPU with BF16 support and NVML cumulative energy readings. Allow at least 500 MB outside the source tree for sixteen training checkpoints.
3. Set `$monitor` to the executable filename of the Windows game or competing application. Leave that application closed. Do not copy one environment's package search path to the other.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$run = Join-Path (Split-Path $PWD -Parent) ("x288-v240-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run | Out-Null
$env:X288_SIZE = '8B'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
$env:X288_TOKENIZER_JSON = "$weights\8B\tokenizer.json"
$env:X288_TEST_NVRTC = '1'
& $py -B -m unittest release24.test_runtime24 release24.test_prefill24
$env:X288_TRAIN_CPU_TEST = '1'
& $torch -B -m unittest release24.test_training24
Remove-Item Env:X288_TRAIN_CPU_TEST, Env:X288_TOKENIZER_JSON, Env:X288_TEST_NVRTC
```

## Run the five campaigns sequentially

The reference runs use the same verified 8B checkpoint as the new independent-input and document workloads. The graph compiler, initial warmup and model loading stay outside the inference windows. Each training comparison starts from newly initialized parameters. Avoid concurrent GPU work.

```powershell
& $py -B -u release24/run24.py replication --model-dir "$weights\8B" --folder "$run\replication" --monitor $monitor --wait
& $py -B -u release24/run24.py inference --with-prefix --model-dir "$weights\8B" --folder "$run\inference" --monitor $monitor --wait
& $torch -B -u release24/run24.py training --scratch "$run\checkpoints" --folder "$run\training" --monitor $monitor --wait
& $torch -B -u release24/run24.py extended --scratch "$run\checkpoints" --folder "$run\extended" --monitor $monitor --wait
& $py -B -u release24/run24.py long --model-dir "$weights\8B" --folder "$run\long" --monitor $monitor --wait
```

The [admission check](idle24.py) requires six consecutive readings at least two seconds apart. Each must show at most 12% utilization, no more than 65 W, at least 8,500 MiB free and no monitored process. These are study thresholds for this board. They do not prove exclusive access. The monitor continues at approximately two-second intervals and at measurement boundaries. If the process returns, the runner refuses to issue a completed admission record. No process names or IDs are archived. Without `--wait` the runner exits at the first busy sample. It never suspends applications or changes clock, voltage or power settings.

Use a new empty directory after a failed phase. A partial data file is diagnostic only. A replay run needs the same precision mode and greedy policy. The final-layer shortcut can be disabled with `--no-tail` for diagnosis. Report that variant separately. The main independent pass includes ten loopback checks on an ephemeral port. The [long extension](LONG.md) uses a separate 8,464-position allocation. It measures the engine directly at 4,096 and 8,192 formatted tokens. The document comparison reuses the loaded model and adds one 648 MiB session buffer. No browser opens.

## Inspect new results

The following command replaces the release data and dashboard in the **current checkout**. Use it only in a disposable copy. It validates measurements before importing them. Keep the original ZIP and all raw measurement folders.

```powershell
python -B -S release24/audit240.py --collect $run
python -B -S release24/audit240.py
```

The [dashboard](dashboard.html) works offline. The HTML embeds the JSON derived by the auditor. Rebuild the [PDF](X288-v2.4.0-EN.pdf) with `python -B release24/report.py` in a ReportLab environment that can read the bundled IBM Plex fonts. Review the date, descriptions, hardware and measured interpretation for any new campaign. A regenerated tree differs from the signed-off release manifest.

## Try the optimized chat service

With `X288_SIZE=8B` and the verified inference environment, run the following command only when you want a foreground service in your own shell.

```powershell
& $py -B release24/serve24.py --model-dir "$weights\8B" --port 8288
```

The loopback service keeps the [existing chat API](../docs/API.md), model name `x288-qwen3-8b`, a 2,048-token formatted input limit and a 256-token answer limit. It uses the new independent prompt path. Document reuse requires an explicit private session in [prefix24.py](prefix24.py). The shared HTTP handler never passes a document cache between users. The older server remains available with its original behavior.
