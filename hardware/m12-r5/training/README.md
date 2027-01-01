# Resident mini-batch training

A 16-input network learns to distinguish a horizontal stripe from a vertical
stripe on a noisy 4 × 4 grid. The same 12 ReLU units and one linear output
serve both training and evaluation. All 217 parameters change during the run,
including the 13 biases.

Run `python -B -S training/audit.py` from the R5 root with Python 3.11 or
newer. The audit uses the standard library and compares its result byte for
byte with `results.json`. Use `--write` to regenerate the record after changing
the workload. These are CPU references. The RTL harness must separately
capture and verify the device stores.

## CPU results

| Arithmetic | Split | Correct before | Correct after | Loss before | Loss after |
| --- | --- | ---: | ---: | ---: | ---: |
| BF16 operands, FP32 accumulator | Train | 19/32 | 32/32 | 0.493233 | 0.267265 |
| BF16 operands, FP32 accumulator | Held out | 21/32 | 30/32 | 0.493141 | 0.285272 |
| FP32 multiply and add | Train | 19/32 | 32/32 | 0.493275 | 0.267103 |
| FP32 multiply and add | Held out | 21/32 | 30/32 | 0.493148 | 0.284957 |

Both paths start from identical parameters and follow the same sample order.
Their final maximum absolute differences are 0.002538 in parameters and
0.003148 in scores across the 64 images. A strictly positive score predicts
horizontal (+1). Every other score predicts vertical (-1). The table reports
half mean squared error computed in fixed sample order with binary64 arithmetic
on the stored FP32 scores. All endpoint scores come from full evaluations
before the first update and after the eighth.

## Fixed synthetic data

Each clean grid has four pixels at 0.75 in one row or column and twelve at
-0.25. For each orientation and location, two independent noise draws add an
integer from -8 through 8 divided by 64 to each pixel. Each noisy grid and
its exact negative share the label. This balances polarity, so linear
correlation between any single signed pixel and the target vanishes. Each
split contains 16 such pairs. Seeds 5288 and 6288 respectively generate and
shuffle the training and held-out splits. No image appears in both splits.

The test measures transfer to new noise on the same eight underlying patterns.
Members of a contrast pair are dependent. Accuracy on these 32 examples does
not estimate performance on natural images. The fixture design, initialization
and rate were selected using training behavior. No seed sweep is claimed as
a measure of robustness. Python's Random with seed 1288 initializes each
parameter from integers -64 through 64 divided by 256.

## Device schedule

`train.build()` returns an initial word image and a list of stages under
`train`. Each job is a pair of descriptor and expected result. The host sends
only the initial image and the 80-bit descriptors. The expected words remain
in the test harness. There are 1,354 initialized words, 64 stages, 6,808
descriptors, 58,184 BF16 product terms and 739 distinct destinations. Each
stage has unique destinations and can run in any job order. A barrier separates
successive stages.

Pre-training and post-training evaluation each process four tiles of 16
examples, two per split. Each tile uses the first two stages below. Between
evaluations the network trains for two epochs in the same fixed order, with
four mini-batches of eight per epoch. Each mini-batch uses six stages.

1. Form hidden activations A = ReLU(X W1^T) using 17 terms per row and unit.
   X includes a final column of ones. A has a permanent 13th column of ones.
2. Compute the eight scores s = A w2. A full evaluation tile has 16 scores.
3. Seed each accumulator with its score and subtract the target to store r.
4. Compute the sum of squared residuals and the 96 gated derivatives
   D[i,h] = r[i] w2[h] for A[i,h] > 0, with zero elsewhere.
5. Form gradient sums D^T X and A^T r using strided reads.
6. Apply theta = theta - (0.75 / 8) gradient in place. The destination seed
   preserves each FP32 master parameter. The next batch reads the new values.

Every product uses two operands rounded to BF16 with ties to even. Fused
accumulation rounds to FP32 after each term. The eight `batch_loss` entries
divide the device sum of squared BF16-rounded residuals by 16. Each is a
pre-update loss on a different batch within its epoch. They do not form
a full-split loss curve. The FP32 control rounds products and sums separately.

## Store tracing and independent checks

Pass a dictionary indexed by stage label and then by absolute destination
address to `train.score(stores)`. Values are unsigned 32-bit words. Capture
each score before scratch reuse. The endpoint labels follow
`{pre,post}_{train,heldout}{0,1}_score`. Read 16 consecutive scores starting
at 1546 in each tile. Read address 1875 from `s00_sse_delta` through
`s07_sse_delta` and the final parameter words from `s07_sgd`. The parameter
digest uses ascending addresses and four big-endian bytes per word. Compare
the resulting metrics with `results.json` under `training.bf16`.

| Word addresses | Contents |
| --- | --- |
| 0 through 543 | Training pixels and one bias input per example |
| 544 through 1087 | Held-out pixels and one bias input per example |
| 1088 through 1119 | Training labels only |
| 1120 through 1323 | Twelve hidden rows of 16 weights and one bias |
| 1324 through 1336 | Twelve output weights and the output bias |
| 1337 | Learning rate divided by eight |
| 1338 through 1545 | Sixteen hidden rows with permanent bias inputs |
| 1546 through 1561 | Scores, reused for training residuals |
| 1562 through 1657 | Gated hidden derivatives |
| 1658 through 1874 | Gradient sums in parameter order |
| 1875 | Batch sum of squared residuals |

The audit checks the initialized image and tracks dependencies on held-out
pixels through all stages. Held-out labels never enter device memory. It
rejects five injected faults covering a wrong result bit, a held-out read in
training, an intra-stage hazard, an out-of-partition read and a duplicate
destination. A separate tensor implementation uses exact dyadic fractions
and explicit significand rounding. It checks every expected store by address
and value independently of descriptor execution.

At initialization, central differences check the 217 unquantized derivatives
of the full training loss. Integer evaluation at offsets of ±2^-14 gives
zero absolute discrepancy against the analytic gradients. The smallest
absolute hidden preactivation is 0.0028076171875, so no perturbation changes
a ReLU branch. This check covers the real-valued equations. Quantized
execution is checked separately by the per-store comparison.
