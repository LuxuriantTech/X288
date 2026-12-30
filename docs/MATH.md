# Calculator-assisted arithmetic

[math_mode.py](../math_mode.py) asks Qwen3 to translate a short English word problem into one line of arithmetic. The model selects the operands, operations and grouping. A local Python parser then evaluates that expression exactly. This measures a **calculator-assisted system**. Report plain model answers separately.

For example, if the model writes `(28+14)/7`, the result is `"6"`. A bare `006` also returns `"6"`. The parser rejects `28+14/7=6` in full. A syntactically valid expression can still misinterpret a problem or invent a number. The calculator has no access to the question, reference labels or a list of problem types.

## Calling the route

1. Pass the original question to `math_mode.messages(question)`. The returned list contains one system instruction, four fixed example exchanges and the user question. After trimming whitespace it removes one exact trailing ` Reply with the integer alone.` so the final user turn does not contradict the expression instruction. The function raises `ValueError` on empty questions or chat delimiters.
2. Pass that list to `backend.encode_chat(tokenizer, messages)`. Reserve six additional positions beyond the prefix and generation budget in the benchmark's 512-position arena for the final eight-lane dispatch. The question length is variable. A sample question about theater seats used 264 tokens including the examples and chat wrapper with the pinned 0.6B tokenizer.
3. Pass the complete decoded assistant reply, without chat framing, to `math_mode.answer(text)`. A valid reply returns a canonical decimal string. Treat `None` as a rejected answer. Keep the raw reply for auditing and count rejections in the evaluation denominator. A reply truncated during generation can accidentally form a valid prefix, so record the stopping condition separately.

## Accepted language

```text
expression = product (("+" | "-") product)*
product    = atom (("*" | "/") atom)*
atom       = digit+ | "(" expression ")"
digit      = "0" through "9"
```

Multiplication and division bind more tightly than addition and subtraction. Operators at each level associate left to right. Spaces and tabs may separate tokens. Surrounding spaces, tabs and line breaks are stripped. Internal line breaks, unary signs, decimals, units, Markdown, equal signs and trailing prose invalidate the reply.

Inputs allow up to 160 characters before trimming, 12 digits per literal, 24 binary operators and eight nested parenthesis pairs. Every intermediate rational has a numerator and denominator of at most 96 bits each. Python's standard-library `Fraction` preserves intermediate fractions and negative values. Division by zero, negative final results and nonintegral final results are rejected. The parser never executes model text.

## Matched evaluation

The [benchmark](../math_bench.py) generates 192 replies per checkpoint across the 64 English Math questions in [challenges.py](../challenges.py). It reads the case ID, category and prompt. No expected answer is passed to the model, used to select a route or stored in a generated row. A development pilot on separate v2 questions motivated the suffix removal. All three chat formats were fixed before scoring this set.

| Route | Request | Scoring rule |
|---|---|---|
| Plain | Original user message | Entire stripped reply equals the decimal key |
| Examples | [v2 demonstrations](../instruction.py) followed by the same message | Same as plain |
| Assisted | Four expression examples and the question with the conflicting suffix removed | Require EOS and a valid calculator result equal to the key |

All three use greedy adaptive decoding at W12, a 512-token capacity and a maximum of 48 output IDs including any end marker. The recorded IDs retain EOS. Decoded text excludes the end marker and skips special tokens. The audit counts missing EOS on every route. Only assisted scoring automatically rejects a missing EOS, since an incomplete expression can look valid. Invalid replies remain in the denominator. The assisted score reflects both the prompt change and the calculator. This comparison cannot isolate the effect of either one.

## Run and inspect

In a disposable copy with the inference environment active, set `$weights` to the parent directory of the pinned checkpoints. Start at the source root. The output path is deliberately separate from archived results.

```powershell
$out = (New-Item -ItemType Directory -Path ..\math-rerun).FullName
foreach ($size in '0.6B','1.7B','4B') {
    $env:X288_SIZE = $size
    python -B math_bench.py --model-dir "$weights\$size" --out "$out/math-$size.json"
    if ($LASTEXITCODE) { throw "Generation failed for $size" }
    python -B -S math_audit.py "$out/math-$size.json"
    if ($LASTEXITCODE) { throw "Audit failed for $size" }
}
Remove-Item Env:X288_SIZE
```

[math_audit.py](../math_audit.py) recomputes scores from saved text and frozen keys. It checks case coverage, revision, prompt digest, token bounds, termination, controller transitions, timing consistency and route totals. The [audit tests](../test_math_audit.py) reconstruct the chat digest directly from the prompt sources. Verifying the correspondence between token IDs and text requires a separate tokenizer pass. Neither offline check reruns inference.

Each summary reports exact counts and the number of cases gained and lost by assisted scoring relative to plain scoring. Route totals include input and output ID counts and accumulated microseconds. The wall interval runs from model request start through output ID collection. It excludes tokenization, graph construction, text decoding and calculator evaluation. Runs are grouped by prefix length with one sample per request, so these timings describe the recorded workload only.

Run `python -B -S -m unittest -v test_math_mode test_math_audit` for the offline tests. The [parser tests](../test_math_mode.py) cover precedence, exact fractions, direct answers, malformed or unsafe replies, resource limits and isolation of successive prompts.
