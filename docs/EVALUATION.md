# X288 2.1 evaluation set

The 128 English requests in [challenges.py](../challenges.py) were written individually and frozen before the 2.1 measurement runs. No model outputs, candidate implementation or performance results informed their wording. The set has no numeric template expansion. The longest request has 34 whitespace-separated words. Actual token counts depend on the tokenizer and chat wrapper.

| IDs | Requests | Purpose |
| --- | ---: | --- |
| M-01 through M-64 | 64 | School arithmetic with an exact nonnegative integer key |
| C-01 through C-32 | 32 | Ungraded coding requests for performance measurement |
| D-01 through D-32 | 32 | Ungraded everyday conversation for performance measurement |

Only the **prompt** field belongs in the user message. Keep the ID, category and expected answer outside the model input. The integer instruction is already in each math prompt. For strict exact match, compare the complete trimmed response to the canonical decimal key. Count an explanation, a missing answer or an incorrect value as a miss. Report any constrained or tool-assisted run separately. Keep the denominator at 64 and disclose any failed requests. Coding and conversation results support timing and token comparisons only. Never execute generated code.

## Check the freeze

From the repository root, run `python -B -S -m unittest -v test_challenges`. The [tests](../test_challenges.py) recompute each answer from a separate arithmetic expression, including exact fractional calculations. They also check the schema, uniqueness and absence of normalized text matches across the 400 earlier base, transfer and instruction requests. This comparison ignores case and repeated whitespace. Related arithmetic skills can still appear in both editions.

The SHA-256 digest of `json.dumps(challenges.cases(), sort_keys=True).encode()` is
`499dfb2c707ad9d18e44ffbc2ee17488d1dc9d9b8eeeaec1589453bb2a6b528c`.
It covers the order, labels, prompts and keys.

This is a small, deliberately varied convenience sample. It includes prices, elapsed time, percentages, measurement, counting, distractors and multi-step reasoning. The same author wrote the questions and the separate checks. Public release allows future tuning on these items. Freeze another set before making a new claim about unseen tasks.
