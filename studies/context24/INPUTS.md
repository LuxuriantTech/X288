# Paired input lengths

Each of the 16 original English cases has the same opening facts and closing
instruction at four lengths. Between them, longer versions add whole records
to the end of the shorter version's record list. The shortest version contains
one record. Each version is a single user message. The prefill lengths include
the production chat wrapper and empty thinking block from `generate.chat_ids`.

| Category | Four cases |
| --- | --- |
| Technical review | SQL paging, latency aggregation, inventory imports, archive date sorting |
| Reading and reasoning | Bird surveys, bus transfers, printing quotes, grant eligibility |
| Customer and operations | Parcel inquiry, shift coverage, damaged bowls, van assignment |
| General writing | Radio invitation, seed swap, museum label, bakery toast |

The source of record is `corpus.json`. Its 902 distinct entries are synthetic.
Handwritten scenarios and domain-specific record templates were combined
with varying names, events, quantities and identifiers. For each successive
length, a subset-sum search over available records selected a set whose
token costs filled the remaining space. Each selected set was appended
and removed from consideration for the next increase. The four cumulative
record counts are stored in `cuts`. No records are clipped or padded.
The freeze used tokenization only and did not consult model completions.
Production formatting was checked on all 64 inputs. Each length of 128,
512, 1024 and 2048 tokens occurs exactly 16 times. A changed corpus hash or
unexpected token count raises an error before `build` returns.

Interpret comparisons as paired by family. Extra records change the evidence
and the distance between the anchor and the question. Some tasks use them
directly, while others require ignoring irrelevant details. The structured
records reuse phrasing within a family. This sample cannot isolate a pure
length effect or establish answer quality, broad traffic representativeness,
or behavior beyond 2048 input tokens.

## Verification

Run from the repository root with the production Python dependencies available.
Set `X288_TOKENIZER_JSON` to the local Qwen3-8B tokenizer.json file to include
the exact length and wrong-tokenizer tests. Without that variable the two
standard-library corpus tests still run.

```console
python -B -m unittest discover -s studies/context24 -p test_contexts.py -v
```

| File | SHA-256 |
| --- | --- |
| corpus.json | b29b90100bec5fda7648cb70c9b2cb62df240be882886d141dbb7ffa28c825bc |
| tokenizer.json used for verification | aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4 |
