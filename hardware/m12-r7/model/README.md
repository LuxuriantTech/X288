# Integer Transformer reference

`block.py` evaluates one causal pre-norm block with 8 tokens, 32 channels,
4 heads of 8 channels and a 64-channel ReLU hidden layer. Its 8,192 weights
and 256 input values are synthetic. The inputs represent embedded tokens.
There are no biases, learned normalization gains, positional operations,
tokenizer, vocabulary projection or training steps.

Run the checks from the R7 directory with Python 3.9 or later. Only the
standard library is required.

```sh
python -B model/audit.py
```

```python
from model.block import SEEDS, inputs, forward

for seed in SEEDS:
    data = inputs(seed)
    stages = forward(data)
    print(seed, stages["y"][:32])
```

## Data layout and fixtures

`inputs(seed)` fills each flat array in the order below. Each weight row
contains all input coefficients for one output channel.

| Key | Shape | Generated values |
| --- | --- | --- |
| x | 8 × 32 | −32 to 32 |
| wq, wk, wv, wo | 32 × 32 each | −4 to 4 |
| w1 | 64 × 32 | −4 to 4 |
| w2 | 32 × 64 | −4 to 4 |

The three fixture seeds are 288, 1207 and 4711. Initialize the stream with
`seed % 2147483647`, replacing zero with one. Before each value advance
`state = (16807 * state) % 2147483647`. Emit `state % 65 - 32` for x and
`state % 9 - 4` for every weight, continuing the stream across arrays.
For custom fixtures, `forward` accepts integer elements in [−127, 127].

## Arithmetic

All dot products accumulate as exact integers. Each indicated division
rounds to nearest with ties away from zero. Saturation limits values to
[−127, 127]. Every stage is flattened in row-major order.

| Stage | Shape | Operation |
| --- | --- | --- |
| n1 | 8 × 32 | RMSNorm of x |
| q, k, v | 8 × 32 each | Multiply n1 by the corresponding transposed weights, divide by 16 and saturate |
| scores | 8 × 4 × 8 | Query-key dot product per head divided by 181, including future keys, without saturation |
| prob | 8 × 4 × 8 | Causal softmax per query and head |
| ctx | 8 × 32 | Concatenate the four heads after weighting v by prob, dividing by 127 and saturating |
| proj | 8 × 32 | Multiply ctx by transposed wo, divide by 32 and saturate |
| r1 | 8 × 32 | Saturate x + proj |
| n2 | 8 × 32 | RMSNorm of r1 |
| up | 8 × 64 | Multiply n2 by transposed w1, divide by 16 and saturate |
| act | 8 × 64 | Replace negative up values with zero |
| down | 8 × 32 | Multiply act by transposed w2, divide by 32 and saturate |
| y | 8 × 32 | Saturate r1 + down |

For each token row, RMSNorm rounds and saturates
`32 * a / sqrt(1 + sum(row²) / 32)` for each element a. The implementation
forms `N = 32 * (32 * a)²` and `B = 32 + sum(row²)`. Starting with
`m = isqrt(N // B)`, it increments m if `4 * N >= B * (2 * m + 1)²`,
then restores the sign and saturates.

For each query t, head h and source s, the score index is
`(t * 4 + h) * 8 + s`. Only sources s ≤ t enter the maximum and denominator.
For distance i below that maximum, the lookup table holds
`round(32767 * exp(-i / 16))` for i from 0 through 192. Larger distances
give zero. Each visible probability independently rounds
`127 * lookup / sum(lookups)`. Future probabilities are zero. Two equal
visible scores give [64, 64], while six equal scores give six values of 21.
The context divisor stays 127 in both cases.

## Verification

`digests.json` records SHA-256 for each input and each stage per seed.
Serialize each flat array as consecutive signed little-endian 16-bit integers
without a header. This encoding preserves scores as large as ±713. The 14
stage arrays contain 4,096 values per seed.

`audit.py` checks the frozen digests, regenerates all lookup entries with
70-digit decimal precision and exercises signed rounding, exact RMSNorm
halfway cases, weight ordering, saturation and malformed inputs. It also
tests a future key with the largest possible score and a zero-input block.
For each seed and each of seven nonempty proper prefixes, it changes the
entire suffix and checks the prefix at every stage. Only raw scores for
future keys may change within those rows. These checks cover the software
reference. Hardware execution and timing require separate evidence.
