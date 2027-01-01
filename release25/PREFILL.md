# Independent prompt prefill

The candidate builds new graphs on the resident Qwen3-8B W4, K16/V8 engine.
Every request processes all input tokens. It reads no hidden states, keys,
values, outputs or prefix matches from another request. The resident weight
matrices are immutable. Decode, verification and the proposal tables are
outside this adapter.

## What changes from v2.4

The v2.4 packed weight restore, fused cache write and final 128-position
tail remain enabled. The cuBLAS and cuDNN shapes stay the same as v2.4.
The fast path changes two operations on the prefill graph.

* A warp computes a 128-component query or key head. Each lane handles
  components j, j+32, j+64 and j+96. Each group of 32 retains its five
  shuffle stages. The four partial sums combine as (s0+s2)+(s1+s3),
  matching the former block reduction over zero-padded warp sums. This
  removes shared-memory barriers and reduces the head grid from 40 to
  five blocks per token. The rotary expression explicitly fuses its final
  multiply-add to match the reference compiler output. Values are copied
  unchanged. Each block contains eight warps.
* Four adjacent gate and up activations travel together in 64-bit loads.
  The SiLU operation and multiplication still use FP32, followed by one
  half conversion per result. Each row uses 12 blocks of 256 threads.
  The final trimmed layer uses the same 128 rows as v2.4.

The candidate can also keep additional restored FP16 copies of W4 matrices.
After the base cache is resident the planner queries the device's free bytes.
It admits at most the smaller of the configured extra budget and free bytes
above a 2 GiB reserve. The default extra budget is 2 GiB. Each layer offers
QKV, attention output, gate/up and down in order. The planner skips base
cache hits and matrices too large for the remaining budget. A matrix uses
two bytes per element. Admission can be zero. The reserve is a snapshot,
not a guarantee against concurrent allocations. Setup errors propagate.
The measured extra bytes cover matrix buffers only. CUDA modules, graph
objects and driver allocations also consume memory.

## Capture and lifetime

Use a single stream, the nova cached route and exclusive graph construction.
With a resident engine and an ExitStack that owns the programs, register
callbacks in the following order. The function make must enter each new
program on this same stack. The live v2.4 graphs and the candidate graphs
can then alternate on the exclusive arena.

    stack.callback(prefill24.release, engine)
    with prefill24.install(engine, tail=True) as baseline:
        reference = {n: make(n) for n in lengths}
    stack.callback(prefill25.release, engine)
    with prefill25.install(engine) as candidate:
        trial = {n: make(n) for n in lengths}

Inspect the metadata after leaving the capture context. The source_sha256
field covers the inherited v2.4 module. The fast_source_sha256 field covers
the extra module. The extra_weight_bytes and extra_matrices fields exclude
the base cache. The candidate restores the baseline weight dictionary and
GPU object when capture ends. The new buffers and module stay alive until
all candidate graphs have closed and prefill25.release runs. The shared
v2.4 module is released separately after both sets of graphs have closed.

For isolation, fast=False keeps the v2.4 kernels and budget=0 disables
additional matrix copies. Close and release existing candidate graphs before
changing either setting. Recheck exact token IDs for every evaluated prompt.
Preserve any failed comparison separately. Host checks cannot establish GPU
parity, transferability to other compilers, latency or energy savings.

## Host verification

From the repository root with the inference dependencies, set X288_SIZE=8B
and X288_TEST_NVRTC=1, then run

    python -B -m unittest discover -s release25 -p test_prefill25.py -v

These tests exercise matrix admission, the reduction tree, tensor offsets,
PTX compilation for compute_89, and production graph planning on a simulated
device at 1024, 2048, 4096 and 8192 tokens. They also check restoration after
an aborted capture and repeated cleanup. No GPU context is created.
