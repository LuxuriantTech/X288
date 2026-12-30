# Contributing to X288 v2.3.0

Describe the problem, your change, the test that catches the original failure and the observed result. Run these checks from the repository root with standard Python. Use `python` on Windows if needed.

```sh
python3 -B -S audit.py
python3 -B -S -m unittest -v test_serve test_evidence test_probes test_challenges test_controller test_math_mode test_math_audit test_bank test_release21 test_coach22 test_holdout22 test_score22 test_trace22 test_width22 test_campaign22 test_holdout23 test_trace23 test_draft23 test_project23 test_campaign23
python3 -B -S peers/exllama/verify.py
```

These checks use saved measurements and a simulated server backend. On an untouched release, also run `python3 -B -S audit.py --manifest` before editing. The manifest covers the entire release, including documentation.

To change the hardware selector, rerun `python -B -S -m rtl.check_stop23 --synth --out ../x288-stop-check.json` with Icarus and Yosys, and inspect both the simulation and the separate combinational proof. See the [logic test boundaries](hardware/README.md).

## Evidence for a change

- For decoding changes, compare complete token sequences with the matching scalar implementation. Include a rejected proposal, a repeated span, an early stop inside a block and a final single token.
- For performance claims, include the GPU, driver, runtime, model revision, precision, workload, generation limits, concurrency, warmup, trial order and timing boundaries. Separate decode speed from end-to-end throughput and GPU energy from whole-system energy.
- Preserve the original records. Save new runs separately and report failures, regressions and exclusions alongside successful trials. If public cases guided tuning, freeze a fresh evaluation set before measuring generalization.
- Use redistributable fixtures. Exclude weights, credentials, private prompts, machine-specific paths and dependency caches. Inspect the staged diff and file list before submitting.

**Hardware warning.** The [reproduction guide](REPRODUCE.md) describes the tested Windows and NVIDIA setup. Inference can occupy most of the available GPU memory and interfere with other workloads. Check compatibility and free memory first. Run one benchmark at a time on an idle GPU.
