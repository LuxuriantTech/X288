# M12 R5 | Handwritten digit inference

The frozen INT8 classifier recognizes **1,676 of 1,797 held-out digits (93.27%)**
in the offline reference. It makes 121 errors and has no tied winning scores.
Batch 0 covers the first 36 test rows and scores 35/36. Its accuracy cannot
stand in for the full split. These figures describe CPU replay. Any RTL
coverage or timing must come from separate execution records.

## Data attribution and license

E. Alpaydin and C. Kaynak (1998).
[Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49)
[Dataset]. UCI Machine Learning Repository.
[UCI record and licensing](https://archive.ics.uci.edu/dataset/80/optical+recognition+of+handwritten+digits).
The two data files retain the
[Creative Commons Attribution 4.0 International license](https://creativecommons.org/licenses/by/4.0/).
UCI and the creators do not endorse this workload.

Files `optdigits.tra` and `optdigits.tes` come byte-for-byte from the
[UCI archive](https://archive.ics.uci.edu/static/public/80/optical+recognition+of+handwritten+digits.zip)
(SHA-256 `0d7b054fea010270e9b3f06411c654c5e59547732ad626381980baffe0a23fb0`).
Preserve their LF line endings. File digests and per-class counts are in
`results.json`. The fitted weights, packed inputs, predictions and metrics
were produced for this study. No training software from UCI is included.

UCI reports 30 training writers and 13 different test writers. The files
provide 3,823 training rows and 1,797 test rows, with no writer identifier.
The audit verifies the official files, class counts and absence of identical
64-feature vectors across splits. It relies on UCI for writer separation.
Each row has 64 counts in 0..16 followed by a digit in 0..9. Each count covers
one 4 by 4 region of a normalized 32 by 32 binary image. All 64 features
retain the supplied order. No row is shuffled, omitted or augmented.

## Reproduce offline

Use Python 3.11 or newer from the release root. No installed packages,
network access or accelerator are required.

```text
python -B -S inference/train.py
python -B -S inference/audit.py
```

The first command fits the model and checks every coefficient against
`weights.json`. The second repeats the fit, checks every input pair and
descriptor, independently decodes both signed bytes per operand, compares
all 17,970 store words to scalar predictions and checks `results.json` byte
for byte. The optional `--write` flag on each command regenerates its own
JSON file after an intentional change.

## Model and controls

The host fits regularized linear discriminant analysis using only
`optdigits.tra`, with equal class priors. For each class c, compute its mean
m_c. Divide the pooled within-class scatter by 3,823 minus 10 and add the
identity matrix to give S. Solve S w_c = m_c and set b_c = -0.5 m_c^T w_c.
The implementation uses Python binary64 arithmetic and pivoted Gauss-Jordan
elimination. The ten coefficient rows contain 64 slopes and one bias each.

To encode the bias, append 64 to each input and divide each intercept by
64. Multiply all 650 coefficients by one common scale of 127 divided by
the largest absolute coefficient, then round to the nearest integer with
ties to even. This yields values in -127..127. No rescaling is needed for
argmax. The binary64 classifier also scores 1,676/1,797. Two predictions
change after quantization. Always predicting the training majority class
(1, ahead of 3 by the lowest-index tie rule) scores 182/1,797. Zero weights
choose 0 on every tie and score 178/1,797.

The audit forces a negative score and two tied maxima into a copy of the
first store map. The scorer must change its first prediction from 0 to 1.
It must also reject missing or extra addresses and out-of-range words.
Rows of the confusion matrix are true classes and columns are predicted
classes, both ordered from 0 through 9.

## Device boundary

`infer.build(batch=0)` returns one initial SRAM image and one stage under
`infer`. Each job pairs an 80-bit descriptor with its expected unsigned
32-bit word. **Only the image words and descriptors go to the device.**
Training, data packing, argmax and evaluation run on the host. Expected
words and labels remain outside the device. The host checks a complete
set of writes before reuse of the address range.

| Word range | Full batch contents | Words |
| --- | --- | ---: |
| 2048..2377 | Frozen coefficients, class-major | 330 |
| 2378..3565 | Input vectors, sample-major | 1,188 |
| 3566..3925 | Uninitialized score destinations, sample then class | 360 |
| 3926..4095 | Unused | 170 |

Each independent score takes one unseeded DOT2 descriptor with both
strides equal to one. Each vector ends with a bias term and a zero pad.
The first value in a pair occupies bits 7..0 and the second bits 15..8.
Bits 31..16 are zero. The 33 terms execute 66 signed byte products,
including one padding product. The worst-case absolute sum is bounded by
(64 x 16 + 64) x 127 = 138,176, well inside signed 32-bit range. No
intermediate narrowing or chained operations are needed.

Batches 0..48 contain 36 rows each. Batch 49 contains 33 and keeps the
same bases. Reuse weights across batches or reload the complete image
each time. The 50 independent batches cover 17,970 descriptors, 593,010
DOT2 terms and 1,186,020 byte products including padding.

For batch b, pass `infer.score(stores, b)` a mapping whose key is the
stage label (for example `digits_000`) and whose value maps integer word
addresses to observed unsigned store words. The scorer interprets words
as signed two's-complement scores and selects the lowest class on ties.
Detect duplicate writes in the capture layer before reducing them to a
dictionary. The full-split store digest uses ascending batch then ascending
destination, each word serialized as four little-endian bytes. The batch
program digests cover compact sorted-key ASCII JSON from `build(b)`,
including the expected words.
