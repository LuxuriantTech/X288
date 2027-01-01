# Reproducing the context and training experiments

Start at the repository root. Preserve the published files. The [tagged release instructions](../../REPRODUCE.md) cover the model files, Windows runtime and earlier experiments. This study adds its own inputs and scripts without changing the engine.

## Audit without a GPU

Use CPython 3.12 or 3.14. These checks require only the standard library. The test suite also has two optional runtime tests.

```powershell
python -B -S audit.py --manifest
python -B -S studies/context24/verify24.py
python -B -S -m unittest discover -s studies/context24 -v
```

The first command checks the repository inventory and earlier measurements. The second reconstructs schedules, checks scalar equality, replays verification decisions, resamples task families, checks training records and compares the resulting numbers with the archived JSON and dashboard. The third exercises corruption cases. Offline checks cannot recover unsaved GPU state, recompute model logits or independently observe a physical energy meter.

The raw records are [inference](results/inference.json), [source code](results/source.json), [crossover](results/paired.json), [training](results/train.json) and [graph replay](results/graph.json). Frozen [task inputs](results/inputs.json) and [code inputs](results/source-inputs.json) include exact formatted token IDs. [Summary](results/summary.json) contains derived quantities. No model weights, optimizer state, executable binaries or process names are included.

## Collect new inference measurements

Use the verified Qwen3-8B directory and the inference interpreter from the [release setup](../../REPRODUCE.md). Both controllers use the same loaded W4 transformer weights. Use one physical NVIDIA GPU with a cumulative energy meter. Close competing loads for a dedicated replication and record the conditions separately. The published run used a shared GPU.

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$run = Join-Path (Split-Path $PWD -Parent) ("context-repeat-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run | Out-Null
$env:X288_SIZE = '8B'
$env:X288_TOKENIZER_JSON = "$weights\8B\tokenizer.json"
& $py -B -m unittest studies.context24.test_contexts
& $py -B -u studies/context24/bench24.py --model-dir "$weights\8B" --out "$run\inference.json"
Remove-Item Env:X288_TOKENIZER_JSON
Remove-Item Env:X288_SIZE
```

The runner validates the prompt bank with the actual tokenizer. It times all 32 primary windows, runs the eight code windows, then the eight mixed crossover windows without unloading the model. The latter two produce `source.json` and `paired.json` in the same folder. A `.partial` file records intermediate progress and cannot serve as completed evidence. Use a new directory for any retry.

Each collection script accepts an optional `--monitor example.exe` on Windows. The process check samples presence at the start and end of each window or training run. Only two booleans are saved for the boundary observations. With monitoring disabled, the absence of a detection carries no information about competing activity.

## Train from scratch

Use a separate 64-bit Python 3.12 environment with PyTorch 2.10.0+cu128 and NumPy. Set `$torch` to that interpreter. The inference environment and training environment use different Python versions. Use the same NVIDIA device and driver for all experiments. Allow at least 500 MB outside the source tree for the sixteen checkpoints. Keep the two campaigns sequential.

```powershell
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:X288_TRAIN_CPU_TEST = '1'
& $torch -B -m unittest studies.context24.test_train24 studies.context24.test_graph24
Remove-Item Env:X288_TRAIN_CPU_TEST
& $torch -B -u studies/context24/train24.py --out "$run\train.json" --scratch "$run\scratch"
& $torch -B -u studies/context24/graph24.py --out "$run\graph.json" --scratch "$run\scratch"
python -B -S studies/context24/verify24.py --folder $run --write
python -B -S studies/context24/verify24.py --folder $run
```

The training runs use the original source files as a byte corpus. Changing a file selected by [the sampler](train_audit.py) invalidates the experiment. See [training](TRAINING.md) and [graph replay](GRAPH.md) for all measurement boundaries. Keep both hits and misses when comparing time to a fixed validation loss.

## Rebuild the published presentation

In a disposable copy with the original measurements, run `python -B -S studies/context24/verify24.py --write` to regenerate the summary and the data embedded in [the dashboard](dashboard.html). Run `python -B studies/context24/report24.py` with ReportLab available to build the [English PDF](X288-Context-and-Training-EN.pdf) using the bundled fonts. The report describes this session, including its shared load, date, memory budget and historical comparison. Review those statements before using it with other data.
