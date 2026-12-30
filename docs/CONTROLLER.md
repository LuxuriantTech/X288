# Choosing how many tokens to verify

[Controller](../controller.py) makes one decision per dispatch. It uses the remaining token budget and the results of earlier dispatches in the same request. It never sees the prompt, token IDs, reference answers, task label or wall clock. Create a fresh instance for each request.

The first token comes from prefill. After that, a graph of width four checks up to three proposed tokens against greedy model predictions. The first wrong proposal is replaced by the model's prediction, and the block ends. A full block can therefore commit four tokens. An end marker or the token limit can shorten any block. Width selection only changes the amount of work attempted.

## Decision rule

1. Start at four. On this GPU, widths one and two saved little time per dispatch. Narrowing after several misses could waste a new opportunity to copy a phrase.
2. Before the first successful copy, try eight on the next step if the previous suffix matched exactly one earlier token. In the archived requests, that weak match sometimes preceded a long repeated span. A zero-length match provides no such signal.
3. After any block commits more than one token, stop making these early probes. A full block of four or eight promotes the next width to eight. A partial block returns it to four.
4. For one or two tokens left, select that exact width. With three or four tokens left, select four. The verifier enforces the limit when a graph has extra lanes.

Call **choose(left)** before the dispatch. After it completes, call **observe(width, committed, overlap)**. Overlap counts matching suffix tokens before the proposal, capped at 24. A scalar step reports zero. The controller accepts a short final commit even when the remaining budget was large.

## Development replay

The [offline tests](../test_controller.py) rebuild the suffix search using just the current history. After each decision, replay consumes the stored greedy answer token by token to emulate the verifier. The decision sees the configured budget, even for requests that ended early. Running this procedure with the two older rules reproduces every width, commit count and overlap in all 480 archived traces from [240 requests](../results/live.json).

To estimate cost, multiply the dispatch counts by the following median times in microseconds, then sum across widths. Each [calibration sample](../results/width-calibration.json) averaged 16 graph launches including the host read. Seven samples per width followed one warmup on a single RTX 4070 Ti with the Qwen3-0.6B W12 model. The replay uses the 40-token calibration for every chat prompt and the 256-token calibration for the [12 fixed prompts](../results/0.6B-w12.json).

| Calibration prefix | Width 1 | Width 2 | Width 4 | Width 8 |
| --- | ---: | ---: | ---: | ---: |
| 40 tokens | 2652.3125 | 2658.8375 | 2687.025 | 2777.06875 |
| 256 tokens | 2674.5875 | 2691.2875 | 2755.1875 | 2880.9875 |

**The following times are replay estimates.** They exclude prefill and assume a constant cost per width. The 240 requests were used to choose the rule and cannot establish performance on unseen inputs.

| Rule | Chat dispatches | Chat decode estimate | Fixed decode estimate |
| --- | ---: | ---: | ---: |
| v1 | 8,267 | 22.233 s | 658.91 ms |
| LiveWidth | 8,577 | 22.879 s | 675.60 ms |
| Controller | 8,233 | 22.178 s | 658.52 ms |
| Continue probing after the first copy | 8,204 | 22.201 s | 658.36 ms |
| Always eight when budget permits | 8,144 | 22.544 s | 666.20 ms |

The controller used widths 1, 2, 4 and 8 respectively on 176, 169, 7,152 and 736 chat dispatches. Always using eight where possible required the fewest launches, but each wide launch cost more. The estimated time reduction against v1 was just 0.25% overall, small enough to disappear in measurement noise. Coding improved by 0.90% while math and conversation each regressed by about 0.03%. The [separate GPU experiment](PERFORMANCE.md) tests the frozen controller on 128 new questions. The earlier estimates do not enter those results.

From the release root, run `python -B -S test_controller.py -v` to check the archived traces and controller counts. The tests use only the Python standard library.
