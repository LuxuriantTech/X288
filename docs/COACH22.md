# One-pass calculator coach

[coach22.py](../coach22.py) asks the model for one expression in the requested units. A local calculator evaluates the reply. Model weights stay unchanged. Compare this route separately from unaided generation.

## Development rationale

Historical 2.1 replies included mixed time units, reversed comparisons, percentage factors written as decimals and replies that appended an equals sign and a computed result. The fixed prompt demonstrates six calculations covering changes in stock, elapsed minutes, a discount, a comparison, an inverse calculation and an equal share. All questions receive the same examples. The code neither classifies questions nor selects a formula from the input. For rounding problems the prompt asks the model to supply the whole number directly. The calculator never rounds.

## Contract

1. Build the chat with `coach22.messages(question)` and `backend.encode_chat`. The user message follows the [2.1 suffix rule](MATH.md). In a local check, a one-character question `?` occupied 349 tokens including all examples and Qwen3 chat framing. Measure the actual prefix before generation. Aim for at most 440 prompt IDs and reserve 48 output IDs and six extra verifier positions in the 512-token capacity. The benchmark rejects prefixes longer than 458 IDs.
2. Generate once, stopping on the first EOS. Reject a reply without EOS even if the visible text looks complete. The caller must enforce termination because `coach22.answer(text)` receives decoded text only.
3. Remove EOS and pass the full decoded reply to `coach22.answer`. The result is a canonical nonnegative integer string or `None`. Count all rejected replies in the denominator. No retries, answer-key checks or second model calls occur in the route.

## Format recovery

The [2.1 arithmetic parser](../math_mode.py) evaluates every accepted expression with exact fractions. The coach allows normal arithmetic signs `×`, `÷` and `−`, one pair of inline backticks and ordinary decimal literals such as `0.25`. It converts decimal digits into parenthesized fractions before parsing, so `3/0.5` gives 6. Decimal literals allow up to 12 digits total and require digits on both sides of the point. The original 160-character cap applies before normalization and the underlying parser checks expression limits after expansion.

One optional equals sign is accepted only when the right side is a bare integer and both sides independently evaluate to the same value. Thus `2.5 × 4 = 10` passes while `2.5 × 4 = 11` fails. Multiple lines, chained equations, named variables, trailing prose, clock notation and percent signs are rejected. The parser never guesses which of several numbers the model intended.

Syntactic validity and arithmetic consistency cannot establish that the chosen quantities or operations solve the problem. A direct integer can also be a guess. Measure task accuracy against independent answers after generation.

## Matched comparison

The 2.1 questions were used during development. The six examples and parser were frozen before generating replies on the [new 2.2 set](../holdout22.py). The [generation script](../arith22.py) reads only IDs, categories and prompts for the Math cases. It generates two replies to each of 64 questions on each checkpoint, using the same W12 weights, adaptive controller, shared decode bank, 48-ID limit and EOS rule. Prefixes are grouped by length. No output is chosen based on an answer key.

[The scorer](../score22.py) compares three counts against the same 64 expected integers.

| Count | Generated reply | Parser |
|---|---|---|
| `previous` | 2.1 expression prompt | 2.1 |
| `parser_only` | Same saved reply as previous, without another model call | 2.2 |
| `assisted` | 2.2 coach prompt | 2.2 |

The parser-only comparison measures the effect of format recovery on the previous replies. Comparing assisted with parser-only changes the prompt while holding the parser fixed. Both generated routes use a calculator. A **gain** means only assisted answered correctly, and a **loss** means only previous did. A missing EOS or an unparseable result is invalid even if the visible text begins with the correct number. A valid but wrong integer is a separate error.

The files preserve the model revision, chat digest, prefix and output IDs, decoded text, termination flag, dispatch trace and timings. Per-route totals include prompt and output ID counts, requests without EOS and accumulated prefill, decode and wall microseconds. The wall interval runs from starting the model request through collecting its output IDs. It excludes graph setup, tokenization, text decoding and calculator evaluation. Each request is measured once, so interpret timings as descriptive for this workload.

## Reproduce

From a disposable copy with the inference environment active, set `$weights` to the directory containing the pinned checkpoint folders. Run in PowerShell from the source root. The new directory keeps archived results intact.

```powershell
$out = (New-Item -ItemType Directory -Path ..\arith22-rerun).FullName
foreach ($size in '0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    python -B arith22.py --model-dir "$weights\$size" --out "$out/arith22-$size.json"
    if ($LASTEXITCODE) { throw "Generation failed for $size" }
    python -B -S score22.py "$out/arith22-$size.json"
    if ($LASTEXITCODE) { throw "Scoring failed for $size" }
}
Remove-Item Env:X288_SIZE
```

## Offline checks

Run `python -B -S score22.py results/arith22-0.6B.json` to score a saved run. The standard-library scorer checks revision, prompt digest, coverage, ID ranges, EOS, controller transitions, timing consistency and totals. Checking that text corresponds to token IDs requires the tokenizer separately.


Run `python -B -S -m unittest -v test_coach22 test_math_mode test_score22` from the source directory. [Coach tests](../test_coach22.py) exercise the fixed examples, exact decimal expansion, accepted notation and rejection boundaries. [Scoring tests](../test_score22.py) use synthetic keys to check the parser-only comparison, matched gains and losses, termination and rejection of altered evidence. These tests require no model or GPU.
