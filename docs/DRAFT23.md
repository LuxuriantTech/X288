# Drafting from short token histories

When a phrase has already appeared in the request, the verifier can try copying what came next. A single shared token is weaker evidence. A previously unseen token gives the local copy rule nothing to follow. [Draft23](../draft23.py) estimates likely continuations for these two situations from earlier model runs. [Width22](../width22.py) still decides how many lanes to use.

## Decision at each step

Call `propose(history, overlap)` with the accepted prefix and output through the current token. The overlap is the length of the longest suffix that already occurred in this history, capped at 24. A return value of `None` preserves the usual local copy, including its most recent tie break and periodic wrap.

| Local overlap | Draft decision |
| --- | --- |
| Two or more tokens | Keep the local copy. |
| One token | Use the table only when the longest available key passes the support rule below. If it fails, keep the local copy. |
| Zero | Use the table, backing off to the empty key if needed. |

Look for the last three IDs as a key, then the last two, then the last one. Stop at the first key present. The empty key always exists. Its seven predictions also cover entirely unseen histories.

For width **B**, use the first **B − 1** guesses. A scalar step uses none. The model still verifies each guess, commits the first correction and discards later guesses. Seven correct guesses at width eight allow **eight** committed tokens because the last prediction comes from the model. End markers and the generation limit still stop the block. The trace reports the original local overlap even when the table supplies the guesses.

## Building the table

The training input is an explicit list of earlier archives with pinned SHA-256 digests. Each request contributes one greedy continuation per model, regardless of the number of timing trials. For each adjacent pair of generated IDs, count the second ID as the successor of the context ending in the first. Up to two prompt IDs can supply initial context. Prefix membership also determines whether a source ID is new to the request.

* Two- and three-token contexts count every observed successor.
* One-token and empty contexts count only cases where the source token has never appeared earlier in that request. This specializes the shorter contexts for the fallback.
* Select the most frequent successor for each context. Break ties by the count in the next shorter context, then by lower token ID.
* Permit replacement at overlap one only for contexts of at least two tokens whose winning successor occurred at least three times and accounts for at least one third of the observations for that context.

Precompute seven guesses starting from each stored key. Append the predicted ID and use the same longest-key lookup on the resulting context for the next guess. This bounded procedure also handles cycles. The runtime lookup uses no task labels, expected answers or future generated tokens.

## Development replay

The development table used the 240 [v2.0 requests](../results/live.json) and 128 [v2.1 requests](../results/speed-2.1.json), yielding 16,500 successor observations. We compared rules on archived v2.2 calls. Their full prompts and full greedy outputs were disjoint from the development table's training examples. Shorter phrases and task formats may recur.

The numbers below count **decode dispatches**. Each request contributes once. Replay chooses the width and guesses before consuming recorded scalar predictions. It reproduced every archived v2.2 vector trace. The final column shows the cost of always replacing local one-token matches, even with weak evidence.

| Archived v2.2 traffic | v2.2 baseline | Replace zero only | Apply support rule | Replace zero and one unconditionally |
| --- | ---: | ---: | ---: | ---: |
| [0.6B, 128 requests](../results/traffic22-0.6B.json) | 4,126 | 3,790 | 3,773 | 3,976 |
| [1.7B, 48 requests](../results/traffic22-1.7B.json) | 1,635 | 1,518 | 1,510 | 1,591 |
| [4B, 48 requests](../results/traffic22-4B.json) | 1,630 | 1,539 | 1,536 | 1,616 |

The largest reduction came from improving zero-overlap guesses. These development counts exclude lookup latency, kernel costs and prefill. They cannot establish a GPU speedup.

## Release table and GPU layout

After choosing the rule, the release refit added the 224 v2.2 request/model pairs. Across all three earlier releases this produced 592 continuations and 26,636 successor observations. The development replay above uses the earlier fit. Replaying the release table on those same v2.2 examples would include training data.

`gpu_table()` builds and caches **1,164,040 bytes** from the five pinned files. Its 29,101 rows contain 15,578 three-token keys, 10,856 pairs, 2,666 singletons and one empty key. Of these, 2,606 permit replacing an overlap of one.

Each 40-byte row contains ten little-endian unsigned 32-bit words. The first two words hold the low and high halves of the unsigned key. Word three is the overlap-one flag. The last seven words are the guesses in generation order. Rows are sorted by numeric key, starting at zero. Starting from a zero key, append each ID from oldest to newest with `key = (key << 18) | (id + 1)`. The offset distinguishes ID zero from absent context. On a miss, discard the oldest 18-bit field and search again.

The table SHA-256 is `468eda09027950332469a3fbdb1152d801df878470dfb129c68434091f27210c`.

From the release root, run `python -B -S test_draft23.py -v`. The standard-library tests rebuild the development and release fits, check every packed row against the CPU proposal, replay the archived dispatches and cover correction, early termination and full eight-token commits.
## Direct CUDA comparison

[The device probe](../probe_project23.py) runs 512 synthetic histories at widths 2, 4 and 8. They include token zero, the highest valid token ID, long periodic repeats, ties, unseen endings, supported one-token overrides and matches spanning multiple 256-thread strides. The longest history has 2,312 IDs. For each of 1,536 launches the entire control buffer, accepted history, proposals and untouched guard values must match [CPU replay](../trace23.py) byte for byte. Of these launches 384 exercise the one-token override. The [saved digest](../results/project23.json) can be recomputed offline. This test is separate from the timed model workloads.
