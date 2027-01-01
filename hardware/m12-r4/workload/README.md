# M12 R4 resident workloads

Run `python -B -S workload/audit.py` from the R4 root with Python 3.11 or newer.
The script recomputes both CPU references, checks every expected word, verifies
stage independence and compares the two JSON records byte for byte. The optional
`--write` flag regenerates these records after an intentional workload change.
The CPU audit does not run RTL or measure performance.

`program.build()` returns an initial SRAM image and two ordered lists of stages.
Each job contains one 80-bit descriptor and one expected 32-bit store value.
Only descriptors and the 1,366 original image words are device inputs. Expected
values stay in the offline scoreboard. Stages require a completion barrier within
their own stream. Any permutation of jobs inside a stage is legal. The two
streams can overlap because their address ranges are disjoint.

| Stream | Initial words | Stages | Descriptors | Accumulation terms |
| --- | ---: | ---: | ---: | ---: |
| Training | 106 | 76 | 3,429 | 11,868 BF16 |
| Inference | 1,260 | 1 | 600 | 10,800 DOT2 |

## Training

The batch contains all 16 ordered pairs from {-1, -0.5, 0.5, 1}. The signed
target is +1 for opposite signs and -1 otherwise. Six ReLU units feed one
linear output. Constants of one in both feature matrices implement biases.
All 25 parameters are trainable. Initialization uses integer draws from -64
through 64 divided by 64 with seed 1288. The seed and learning rate were
selected during fixture development. This checks learning on the training
set and gives no estimate of generalization or seed sensitivity.

Each update takes six stages. The following equations show the unquantized
operations. N is 16, X has a final column of ones, and A includes a final one
after the six hidden activations.

1. Compute the first six columns of A as ReLU(X W1^T).
2. Compute scores s = A w2.
3. Replace each score with the residual r = s - target using a seeded subtraction.
4. Compute the sum of squared residuals and D[i,h] = r[i] w2[h] when A[i,h] > 0,
   otherwise zero. The sum and all 96 gated derivatives are independent jobs.
5. Compute both gradient sums G1 = D^T X and g2 = A^T r using strided reads.
6. Apply theta = theta - (0.25 / N) G to each FP32 parameter in place.

After 12 updates a final evaluation runs stages 1 through 4 without derivatives.
The first score belongs to the original parameters. The final score belongs to
the parameters written by `s11_sgd`. No intermediate host computation supplies
inputs, derivatives, gradients or new weights.

Each floating product rounds its two operands to BF16, with ties to even.
Accumulation uses FP32 fused multiply-add order. In particular, the squared
residual sum uses BF16-rounded residuals. The reported loss is that sum divided
by 2N. The decision rule predicts +1 for strictly positive scores and -1 otherwise.
Loss scaling and decision reporting are offline reductions.

| CPU reference | Initial loss | Final loss | Initial correct | Final correct |
| --- | ---: | ---: | ---: | ---: |
| BF16 operands, FP32 accumulator | 1.289951 | 0.091752 | 8/16 | 16/16 |
| Separate FP32 multiply and add | 1.291482 | 0.091532 | 8/16 | 16/16 |

The audit uses exact dyadic fractions with explicit significand rounding
for an independent tensor calculation. The final maximum absolute parameter
difference between these paths is 0.00063801. Central differences of the
unquantized half mean squared error check all 25 analytic gradients at
initialization. The perturbation is 2^-14 and the smallest absolute hidden
preactivation is 2^-7. No ReLU changes branch. The maximum measured absolute
gradient error is zero for this dyadic fixture. This check covers the local
real-valued derivative, excluding the discontinuities of operand rounding.

## Independent inference

Ten fixed bipolar 5 by 7 glyphs define a signed linear template classifier.
Seed 4288 generates six observations per digit. They have two through seven
distinct flipped pixels respectively and integer magnitudes from 40 to 120.
The audit verifies that every observed sign pattern differs from all templates
and from every other observation. The task measures synthetic corruption
tolerance on held-out variants of the same glyphs. It does not evaluate natural
handwriting or the trained XOR weights.

Each signed INT8 pixel vector and each template has a trailing zero, giving
18 packed pairs. A DOT2 descriptor writes each signed 32-bit class logit.
The 600 logits require 21,600 byte products including 600 padding products.
Offline argmax chooses the lowest class index in a tie. The CPU reference
gets 58 of 60 correct with no ties. Zero-based sample 14 is a 9 classified as
2 and sample 49 is an 8 classified as 0.

## Store trace and memory

`trace_map.json` is the output of `program.trace_map()`. Match by stream,
stage label and destination, independently of completion order. Capture
scores at each `score_stage` before the residual stage overwrites them.
Capture the loss numerator at address 339 in each `sse_stage`. Read the
final parameters from the last update or final SRAM. The parameter arrays
in `results.json` follow ascending word address. Targets in the trace map
are for evaluation. Only the training labels enter SRAM.

| Word addresses | Contents |
| --- | --- |
| 0 through 47 | Training matrix, three words per sample |
| 48 through 63 | Signed training targets as FP32 |
| 64 through 81 | Six rows of two weights and one bias |
| 82 through 88 | Six output weights followed by the output bias |
| 89 | Learning rate divided by batch size |
| 90 through 201 | Hidden rows with permanent bias input in each seventh word |
| 202 through 217 | Scores, then residuals |
| 218 through 313 | Gated hidden derivatives |
| 314 through 338 | Gradient sums in parameter order |
| 339 | Sum of squared residuals |
| 2048 through 3127 | Sixty packed images |
| 3128 through 3307 | Ten packed templates |
| 3308 through 3907 | Ten signed logits per image, class index varying fastest |

Only inputs, constants and original parameters are initialized. The only
initialized locations later written are the 25 trainable parameters. No
stream reads another job's output inside the same stage.
