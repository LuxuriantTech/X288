# Running and auditing X288 v2.5.0

This release measures independent, sequential Qwen3-8B requests and end-to-end training of a separate byte decoder. Every deployment needs its own measurements. Run the commands from the X288 repository root. The downloadable archive contains code and evidence. It excludes Qwen weights, trained checkpoints and local application names from the measurement records.

## Check the evidence offline

With CPython 3.12 or 3.14 and no installed packages, run

~~~powershell
python -B -S audit.py --manifest
python -B -S release25/audit250.py
python -B -S -m unittest discover -s release25 -v
~~~

The first command verifies the source manifest and previous releases. The second runs the [paired inference audit](STATISTICS.md), reconstructs the twelve attention choices, checks HTTP records, verifies both [full-training budgets](TRAINING.md) and checks that the dashboard and first-token plot agree with the summary. Optional runtime tests are skipped in this installation. The evidence supports independent arithmetic and trace checks. Repeating the device measurements requires the runtime below.

## Prepare two Python environments

1. Follow [the original Windows setup](../REPRODUCE.md) for the Qwen3-8B checkpoint and the [pinned inference dependencies](../requirements.txt). Set `$py` to that 64-bit Python interpreter and `$model` to the verified 8B directory containing tokenizer.json. This run uses Python 3.14.11.
2. Set `$torch` to an independent 64-bit Python 3.12.13 interpreter with PyTorch 2.10.0+cu128 and NumPy. Keep its search path separate. Allow at least 500 MB outside the source tree for sixteen training checkpoints. The two optional historical holdout and peer environments are unnecessary.
3. Use a single compatible GPU with BF16 support and NVML cumulative energy telemetry. The tested board was an RTX 4070 Ti. Set `$monitor` and `$second` to two competing Windows executable names, without paths. Close competing workloads before launch. The runner also checks for executable names ending in `-Win64-Shipping.exe`. To monitor only one named program, omit the second argument pair.

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$run = Join-Path (Split-Path $PWD -Parent) ("x288-v250-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $run | Out-Null
$env:X288_SIZE = '8B'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:TOKENIZERS_PARALLELISM = 'false'
$env:X288_TOKENIZER_JSON = "$model\tokenizer.json"
$env:X288_TEST_NVRTC = '1'
& $py -B -m unittest release25.test_prefill25 release25.test_system25
$env:X288_TRAIN_CPU_TEST = '1'
& $torch -B -m unittest release25.test_training25
Remove-Item Env:X288_TRAIN_CPU_TEST, Env:X288_TOKENIZER_JSON, Env:X288_TEST_NVRTC
~~~

## Measure one phase at a time

~~~powershell
$flags = @('--monitor', $monitor, '--also-monitor', $second, '--wait')
& $py -B -u release25/run25.py calibrate --folder "$run\calibrate" @flags
& $py -B -u release25/run25.py inference --model-dir $model --folder "$run\inference" @flags
& $torch -B -u release25/run25.py training --scratch "$run\checkpoints" --folder "$run\training" @flags
& $torch -B -u release25/run25.py extended --scratch "$run\checkpoints" --folder "$run\extended" @flags
~~~

[Admission](idle25.py) requires six consecutive readings at least two seconds apart. Each must show at most 12% utilization, no more than 65 W, at least 8,500 MiB free and no monitored process. The monitor continues at approximately two-second intervals and measurement boundaries. Without `--wait` a busy reading stops the launch. The runner does not suspend programs or change clocks. A returning monitored process invalidates the run. A partial data file is diagnostic only. Start the affected phase again in a fresh directory, preserving the original files. The inference phase reads the calibration folder next to its own output directory.

The inference process times the two paths on a single resident engine. After measurement it exercises the actual loopback API and closes the socket. Each training run initializes all 7,626,880 parameters, executes the scheduled updates and checks the written checkpoint after reloading it. A phase must finish before the next one starts.

## Import new evidence

Use an expendable copy of the release tree. Collection replaces its results, figure and dashboard after validation.

~~~powershell
python -B -S release25/audit250.py --collect $run
python -B -S release25/audit250.py
python -B release25/report.py
~~~

The final command needs ReportLab and the included IBM Plex fonts. A new measurement changes the signed-off contents of the release. Review all explanatory text, figures, results and environment descriptions before distributing a new archive.

## Try a local conversation

Use the verified model, the same environment variables and a local calibration from the same GPU. Run the following in a terminal of your choice. The service binds to loopback only.

~~~powershell
& $py -B release25/serve25.py --model-dir $model --monitor $monitor --also-monitor $second --calibration "$run\calibrate\calibrate.json" --port 8288
~~~

The [chat request format](../docs/API.md) stays the same, using model name `x288-qwen3-8b`. This entry point accepts up to 8,192 **formatted** input IDs, with chat markers included, and up to 256 output IDs. The 131,072-byte HTTP body limit also applies. Generation is greedy and sequential. There is no cross-request prompt cache. Omitting `--calibration` keeps the original attention layout and the direct cache append. Uncalibrated lengths also keep the original layout. At most five input shapes retain executable graphs. The first call at a new shape can take longer. The server stops on a monitored application or Ctrl+C.
