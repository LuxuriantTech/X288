# Numerical fidelity of one synthetic block

The final output has a mean cosine similarity of **0.999750** and mean
absolute error (MAE) of **0.027547** across 32 seeds. Seed 9 produces both
the lowest cosine (0.999701) and the largest single error (0.134581).
Seed 18 has the highest output MAE (0.030369).

Run `python -B -S quality/audit.py` from the R7 root with Python 3.11+
and the standard library. The script recomputes all measurements and checks
`results.json` with relative and absolute tolerances of 1e-12 for floats.
Counts, seed IDs and structure must match exactly. Use `--write` only to
replace the baseline after an intentional change.

## What is compared

Both paths use the same synthetic integer inputs and weights from
`model/block.py` for seeds 288, 1207, 4711 and 1 through 29. Each seed
changes both the tokens and the weights. The independent Python binary64
path divides these values by 16 and keeps all subsequent stages in floating
point. It uses RMSNorm with epsilon 1/256, four heads of width eight,
dot products divided by sqrt(8), and max-shifted softmax over visible keys.
After the output projection and first residual, the second RMSNorm feeds
a 32 to 64 to 32 ReLU network and a final residual. Linear maps have no bias.

For comparison, integer activations use the divisors in `audit.py`:
16 for scores, projection, residuals and down projection, 127 for
probabilities and 32 elsewhere. Each metric compares entire flattened
stages per seed. Means give each seed equal weight. Undefined cosine for
a zero norm is recorded as null and excluded from cosine means. The stage
summary counts defined cosines. The first seed wins ties.

| Stage | Mean MAE | Largest absolute error |
|---|---:|---:|
| First RMSNorm | 0.007827 | 0.015622 |
| Raw scores, including future keys | 0.019717 | 0.107720 |
| Visible probabilities only | 0.003601 | 0.025780 |
| Joined context | 0.012062 | 0.066004 |
| First residual | 0.018598 | 0.081885 |
| Second RMSNorm | 0.015975 | 0.070487 |
| ReLU | 0.007953 | 0.092696 |
| Down projection | 0.020576 | 0.110150 |
| Final residual | 0.027547 | 0.134581 |

These are cumulative discrepancies in each stage's own units. They do
not isolate the contribution of any one operation. The JSON includes
all 14 stages and individual output measurements for each seed.

## Attention checks and limits

All 3,584 future probabilities were exactly zero in each path. Including
these shared zeros lowers probability MAE to 0.002025. Of 1,024 integer
rows, 708 summed to 127 and none summed to zero. Sums ranged from 125
to 129, a maximum deviation from unity of 2/127. The audit preserves that
drift and rejects deviations greater than half a raw unit per visible
entry, the bound for independent nearest rounding. Floating-point row
sums must be within 1e-14 of unity.

For every seed and each of the seven nonempty proper prefixes, the audit
negates all later input components, replacing zeros with ones. All earlier
activations must remain identical in each path, including probabilities.
Raw scores are exempt because future keys are still present before masking.
The 224 probes per path test selected perturbations only.

This is a software comparison on one untrained block. It measures the
effect of the block arithmetic after inputs and weights are already on a
fixed grid. It cannot establish trained-model accuracy, behavior at depth,
RTL equivalence, or physical performance.
