# X288 2.2 evaluation freeze

[holdout22.py](../holdout22.py) contains 128 short English requests written individually before the 2.2 evaluation. The author had access to earlier tasks to check overlap. No candidate outputs or measured results were used to select these questions.

| IDs | Count | Use |
| --- | ---: | --- |
| M22-01 to M22-64 | 64 | Exact integer answers to school arithmetic problems |
| C22-01 to C22-32 | 32 | Ungraded coding requests |
| D22-01 to D22-32 | 32 | Ungraded everyday conversation |

Send only the prompt as the user message. The math prompts already ask for an integer alone. Keep IDs, category labels and keys out of model input. For exact match, compare the full trimmed answer with the stored decimal string. Keep all 64 problems in the denominator, disclose failures and report any tool-assisted results separately. The other 64 prompts support timing and token comparisons. They carry no answer keys. Never execute generated code.

## Verify the set

Run `python -B -S -m unittest -v test_holdout22` in the release root. The [checks](../test_holdout22.py) independently calculate the keys from the stated quantities, using exact fractions where appropriate. They also check the fields, counts and IDs. No prompt matches another in this set or any of the 528 earlier base, transfer, instruction and 2.1 requests after case folding and collapsing whitespace. The longest prompt has 35 whitespace-separated words.

The SHA-256 digest of `json.dumps(holdout22.cases(), sort_keys=True).encode()` covers the ordered records and answer keys.

```text
0a9c1a196dd0a4f96782740cb399e4e631fa0b8e34e8e56fc1f4dee420d1fa40
```

The sample mixes everyday prices, time, quantities, percentages, geometry, counting and inverse problems. It aims for a similar school level to 2.1 without assuming equal difficulty. The same author wrote the prompts and the separate calculations. Distinct wording does not rule out similar underlying operations. Once these cases become public, future tuning on them requires another fresh evaluation to assess generalization.
