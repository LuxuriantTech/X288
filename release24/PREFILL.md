# Independent prefill for Qwen3-8B

The candidate builds a separate graph on the resident single-stream W4,
K16/V8 engine. Every request starts with its full token prefix. The only
persistent matrix reuse is the existing immutable v2.3 weight cache.
The adapter allocates no extra weight or KV buffers. Its separately loaded
CUDA module and captured graph can still consume driver memory.

## Graph construction

Use the repository root and release24 on the Python import path. Construct
the v2.3 reference graphs with the normal engine. Install the adapter only
while constructing the candidate graphs. Both sets can then alternate on
the same exclusive arena.

    from contextlib import ExitStack
    import prefill24
    from wide import Program

    try:
        with ExitStack() as stack:
            with prefill24.install(engine, tail=True) as info:
                candidate = stack.enter_context(Program(engine, route, n, widths, bank=bank))
            # Capture is complete. Read info here and replay while the stack is open.
    finally:
        prefill24.release(engine)

Close all graphs referencing the candidate module before release. If using a
shared decode bank, keep it alive across the programs. Do not construct plans
concurrently on the same engine. The context restores the original methods
on exit, including on construction errors. The candidate module stays loaded
until release. It can be shared by multiple install blocks on the same engine.

## Changes to prompt processing

1. **Unpack eight weights per thread.** Each group of 32 signed W4 values has
   one positive finite binary16 scale. The unpacker uses the unit spacing of
   binary16 numbers between 1024 and 1039. Flipping the sign bit of each
   nibble and subtracting the bias of 1032 recovers the signed integers
   exactly. A packed half multiplication rounds each scaled value once.
   The original FP32 intermediate can represent the exact product of a
   binary16 value and these small integers. The packed path preserves
   subnormals and restores the original lane order in one 16-byte store.
   Cached matrices bypass unpacking as before.
2. **Write the cache from planar K and V.** The attention plan still sees
   full planar inputs. One thread block per position writes eight heads
   directly into the pitched cache using the original compress<8> function
   from decode.cu. This removes one staging launch per layer and the
   corresponding write and reread of 4096 bytes each per position per layer.
   These are logical bytes. Cache hits can reduce physical traffic.
3. **Trim the final layer after full attention.** With tail enabled and
   n >= 512, the output projection, feed-forward pair and down projection
   process the final 128 positions only. Their input context and FP32
   residual pointers advance by (n - 128) rows at their respective strides.
   Temporary activations occupy the start of the existing scratch buffers.
   The reduced activation grid and both residual grids cover 128 rows.
   The last norm still writes its final row to the first hidden slot for
   the vocabulary head. Every layer computes full QKV, causal attention and
   cache writes. No later layer consumes the discarded output positions.

This optimization targets next-token generation. It cannot provide all
prompt hidden states or per-position prompt logits. The original decode
and verifier graphs are unchanged. The final GEMM shapes may cause cuBLAS
to choose different reduction orders. Require exact generated token IDs
against the reference for each evaluated input. On mismatch, close the
candidate graphs and rebuild with tail=False to retain the original GEMM
geometry. Check parity again and report the failed route separately.
If the discrepancy persists, rebuild outside install for unmodified nova.
There is no automatic retry inside a timed run.

## Host verification

From the repository root, set X288_SIZE=8B and X288_TEST_NVRTC=1 with the
production dependencies available, then run

    python -B -m unittest discover -s release24 -p test_prefill24.py -v

Tests cover nibble order, all positive finite binary16 scales, K/V addressing,
exception cleanup and the production engine plan with simulated launches.
The compiler test uses NVRTC for compute_89 without creating a GPU context.
The additional translation unit combines decode.cu and prefill24.cu. It
has no model-width macro dependencies. Real-device graph execution, exact
ID parity and performance require separate measurement.
