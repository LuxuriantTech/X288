# X288 2.3 evaluation set

[holdout23.py](../holdout23.py) provides 128 individually written English requests. The batch was frozen before any 2.3 measurements and before reviewing the new proposal table. The author could see earlier releases to avoid duplicating questions. The longest prompt has 40 words when split on whitespace.

| Cases | Count | Purpose |
| --- | ---: | --- |
| M23-01 through M23-64 | 64 | School arithmetic with an exact nonnegative integer key |
| C23-01 through C23-32 | 32 | Ungraded coding requests |
| D23-01 through D23-32 | 32 | Ungraded conversation requests |

Send only the prompt to the model. The instruction to answer with an integer is already present in each math question. For strict scoring, compare the complete trimmed response with the stored decimal string. Keep all 64 cases in the denominator and disclose failed requests. Report any assisted decoding separately. Coding and conversation tasks support timing and token comparisons only. Never run generated code.

## Independent checks

Run `python -B -S -m unittest -v test_holdout23` from the release root. The [test file](../test_holdout23.py) derives each answer from the quantities in the story, independently of the stored key. It checks IDs, fields and prompt uniqueness against 656 earlier requests from the base, transfer, instruction, 2.1 and 2.2 sets. Text comparisons fold case and collapse whitespace.

The SHA-256 of `json.dumps(holdout23.cases(), sort_keys=True).encode()` covers every field in order.

```text
3539393be52b1ceb98b4858bcb53a1ebf9d9aa73a4933e69e332b8a48b3d41c2
```

Tasks include money, schedules, percentages, measurement, counting, geometry and inverse problems. Related skills recur across releases. The same author wrote the questions and the separate checks. Sample difficulty has not been calibrated against previous sets. Treat comparisons across versions as paired only when using the same requests. Freeze a new evaluation before testing generalization after tuning on these public questions.
