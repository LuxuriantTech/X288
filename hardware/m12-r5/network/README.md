# Optdigits training with 1,210 parameters

This standalone stream trains a 64-input network with 16 ReLU units and ten
linear outputs. It uses both halves of the 4,096-word SRAM. Run it separately
from the paired training and inference streams.

**Four updates reduce loss and cost six correct classifications on the full
test set.** All four steps use the same ten training examples. The broader
test below evaluates the resulting parameters on CPU. The device schedule
contains only 20 held-out images. No learning rate, checkpoint or initialization
was selected by comparing test outcomes.

| Evaluation | Correct before | Correct after | Loss before | Loss after |
| --- | ---: | ---: | ---: | ---: |
| Training batch in stream | 8/10 | 8/10 | 0.258200 | 0.214671 |
| Held-out subset in stream | 17/20 | 17/20 | 0.221899 | 0.204996 |
| Entire held-out split on CPU | 1,594/1,797 | 1,588/1,797 | 0.224572 | 0.207673 |

The table shows CPU references. Compare actual stores using the functions
below. The full-split top-1 accuracy moves from 88.70% to 88.37%. The loss
is the sum of squared deviations from one-hot targets across all ten outputs,
divided by twice the number of images. A lower loss can coexist with more
argmax errors. The largest score wins, with ties going to the lowest digit.
Neither endpoint contains a winning tie.

## Data and CPU initialization

The files in [../inference](../inference/README.md) are the original training
and test splits from E. Alpaydin and C. Kaynak (1998),
[Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49),
UCI Machine Learning Repository, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The data stay
unchanged on disk. This network takes the following preprocessing and
initialization steps on the host.

1. Divide the 64 pixel counts by 16. Compute a separate mean for each feature
   across the 3,823 training rows and round it to the nearest multiple of
   1/64. Subtract this same center from every input, including test inputs.
2. Sum the centered training vectors for each digit. Normalize each of these
   ten directions to Euclidean length 0.5 and round each component to the
   nearest multiple of 1/4096. Use them as the first ten hidden weight rows.
   The remaining six rows use integers drawn uniformly from -64 to 64 and
   divided by 1024. Set all hidden biases to 1/8.
3. For digit c, initialize the first ten output weights to -1/16 and add
   0.75 at position c. Draw the remaining six as integers from -32 to 32
   divided by 1024. Output biases start at zero. All draws use Python Random
   seeded once with 5288, in hidden then output row order.

This is supervised CPU initialization using the entire training split.
The host performs no gradient steps. The ten examples for the four device
updates are the first training example of each digit, in class order. They
also contribute to the initial class means. For the two device test tiles,
take the first example of each digit from the test split and then the second
of each, which gives rows 0 through 19. Test labels are used on the host
for stratification and scoring. They are absent from SRAM and the gradient
path. The subset is included in the 1,797 test rows and is too small to
represent the entire split. The single fixed run establishes neither
convergence nor an accuracy benefit from further training.

## Device program

`mlp.build()` produces 3,271 initialized words and 66 stages under `train`.
Only the initial image and 13,064 descriptors enter the device. Each expected
store word stays on the host. There are 169,340 BF16 product terms and
1,873 distinct destinations. Stage barriers enforce dependencies. Within
a stage any job order is legal. The largest stage has 242 jobs.

Evaluate the two held-out tiles, run four updates on the ten training
examples, then evaluate the training batch and both held-out tiles. The first
training forward pass also serves as its initial evaluation. An evaluation
requires only the first two stages of this update sequence.

1. Compute A = ReLU(X W1^T) using 65 terms per hidden unit. Append constant
   ones to the input and activation rows to implement both layers of biases.
2. Compute S = A W2^T using 17 terms per class.
3. Subtract the one-hot targets from the seeded scores to form R.
4. Compute the sum of squared residuals and D = R W2[:,0:16], with each D
   entry gated by the corresponding positive hidden activation.
5. Compute the summed gradients D^T X and R^T A in parameter order. For each
   of five consecutive 242-word tiles, first store its gradients, then update
   its FP32 parameters in place. Apply theta = theta - (1/160) gradient,
   using a learning rate of 1/16 and batch size ten.

Each step uses 14 stages. All residuals, activation values and hidden
derivatives are complete before the first tile update. Later gradients read
only those frozen tensors and X, so the five tiles implement one simultaneous
update. The device computes and applies all 1,210 gradients each time.
Twelve centered input columns are zero across all ten examples, leaving
12 × 16 = 192 first-layer weights unchanged. All other 1,018 parameters,
including 26 biases, change on every step.

Every multiplication rounds both inputs to BF16 with ties to even. Fused
accumulation rounds to FP32 after each term. The rate scale starts as the
FP32 encoding of 1/160 and rounds to 0.006256103515625 as a BF16 operand.
The device sum of squared BF16 residuals divided by 20 gives the four
pre-update `batch_loss` entries. The table instead uses the original stored
scores and fixed-order binary64 reduction at both endpoints.

| SRAM words | Contents |
| --- | --- |
| 0 through 649 | Ten training rows including bias constants |
| 650 through 1949 | Twenty held-out rows including bias constants |
| 1950 through 2049 | Ten training one-hot vectors |
| 2050 through 3089 | Hidden weights and biases, 16 rows of 65 |
| 3090 through 3259 | Output weights and biases, ten rows of 17 |
| 3260 | Learning rate divided by batch size |
| 3261 through 3430 | Ten hidden rows including bias constants |
| 3431 through 3530 | Scores and then residuals in training passes |
| 3531 through 3690 | Hidden derivatives |
| 3691 through 3932 | Reusable gradient tile |
| 3933 | Sum of squared residuals |

## Reproduction and trace reduction

From the R5 root run `python -B -S network/audit.py` with Python 3.11 or
newer. The audit checks the two dataset hashes, selected examples, image,
stage independence and absence of held-out dependencies in training. Exact
dyadic fractions and explicit rounding reconstruct all 13,064 expected
stores using untiled tensor math. The audit checks unchanged parameters on
each step, perturbs a score to verify the reduction and reproduces
`results.json` byte for byte. Use `--write` after an intentional change.
RTL execution is separate.

Pass captured unsigned store words keyed by stage label and absolute address
to `mlp.score(stores)`. Compare its result with `training` in the JSON file.
Record the score tile before each reuse, the sum of squares in every
`sNN_sse_delta` stage and the five final parameter tiles in `s03_sgd0`
through `s03_sgd4`. The final digest uses address order and four big-endian
bytes per word. Call `mlp.full_test(stores)` separately for the CPU benchmark
under `full_test`. It reads the final parameter tiles, evaluates the full
test split with the same BF16 and FP32 arithmetic, and also evaluates the
original initialization for comparison. No full-test scores enter training.
