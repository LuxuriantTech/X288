# End-to-end digit classification on a host GPU

This experiment asks whether a wider network learns the labeled task and how
BF16 autocast affects its held-out predictions relative to FP32. Every affine
layer participates in backpropagation. Measurements describe PyTorch on the
GPU named in [results.json](results.json). They provide no timing, accuracy,
memory or implementation evidence for X288 silicon, RTL or a mapped kernel.

## Reproduce

Run from the release root in a fresh Python process. Training needs PyTorch
with CUDA and an NVIDIA GPU with native BF16 (SM80 or newer). A recent Colab
GPU runtime supplies the dependencies. The CPU check uses a CPU build or a
CUDA build of PyTorch. The two audit commands use only the standard library.

```sh
python -B -S training/audit.py
python -B -S training/test_audit.py
python -B training/run.py --smoke
python -B training/run.py --gpu
```

The smoke check trains both widths for one FP32 epoch and prints results
without changing the archive. Run the GPU command in a working copy. A
successful run replaces training/results.json atomically. Preserve the
released file separately before regenerating it. Re-run both audits on the
new record. Training reads inference/optdigits.tra and inference/optdigits.tes
when present. Alternatively supply `--data-dir DIR` containing both files.
Absent local data, the runner retrieves only those two files from the
[fixed R5 revision](https://github.com/LuxuriantTech/X288/tree/c14481c5f31ceb00f72b48eec311e468950a755f/hardware/m12-r5/inference).
Both paths enforce the same SHA-256 digests, including line endings.

## Protocol

* Use the original 3,823 training and 1,797 held-out examples. Each example
  has 64 pixel counts and one label in 0 through 9. Subtract the training
  mean of each pixel and divide by its training population standard deviation
  floored at one. Fit no statistic to the held-out split.
* Use a dense 64 → w → w → 10 classifier with biases and GELU after each
  hidden layer. The trainable count is 65w + (w + 1)w + 10(w + 1).
  Width 128 gives 26,122 parameters and width 2,048 gives 4,349,962.
* For each width use initialization seeds 288 and 1206 and CPU shuffle
  seeds 10288 and 11206 respectively. Each precision pair starts from the
  same initialization and epoch permutations. Reverse the precision order
  for the second seed. Train for 20 epochs, each with fourteen batches of
  256 and one of 239. Each run performs 300 AdamW updates on 76,460 examples
  counting repeats. Use mean cross-entropy, learning rate 0.001, weight decay
  0.01, default betas (0.9, 0.999), epsilon 1e-8 and fused AdamW on CUDA.
* The reference uses FP32 with TF32 disabled. The BF16 arm enables autocast
  for forward and loss computation, including BF16 linear operations and
  FP32 cross-entropy. Both keep FP32 parameters, gradients and optimizer
  states. Reduced-precision BF16 reductions are disabled. The runner requests
  deterministic algorithms. Software versions and GPU generations may still
  change numerical results.
* Score both arms in FP32. Record initial training metrics, final training
  metrics and final held-out metrics. Use no early stopping, checkpoint
  selection or test-time fitting. Accuracy is correct predictions divided
  by the full split size, rounded to eight decimals. The six maximum absolute
  parameter changes follow layer order, weight then bias. A positive maximum
  indicates at least one changed entry in that tensor.

## Reading the measurements

For each width, first discard one fresh one-epoch warm-up per precision.
Start each measured run with a new model and optimizer. Data, shuffle indices
and model are resident before timing. Timings cover indexing, forward pass,
loss, backward pass, gradient clearing and optimizer steps, including lazy
state allocation. They exclude downloads, preprocessing, initial and final
scoring, and update checks. `wall_s` is synchronized host elapsed time.
`cuda_ms` is the interval between CUDA events on the current stream and can
include gaps waiting for host dispatch. `peak_allocated_bytes` is the peak
PyTorch CUDA tensor allocation after resetting peak statistics, including
resident tensors. It excludes allocator reserves and other processes.

Compare correct counts within each seed. The two seeds share one test set.
A small difference cannot establish precision equivalence or a general
speed advantage. Host overhead may dominate these short runs. The offline
audit checks the design, count arithmetic, paired initial scores, loss and
accuracy improvement on training data, tensor updates and resource fields.
It cannot authenticate the execution or reconstruct predictions from counts.
No model weights are distributed.

## Attribution

E. Alpaydin and C. Kaynak (1998), [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49),
UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The source files are unchanged. Standardization occurs in memory. Original
experiment code is licensed under Apache 2.0.
