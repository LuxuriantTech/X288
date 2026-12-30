# Verification when the suffix has no earlier match

A suffix draft copies what followed a previous occurrence of the current text. When the current token has never appeared in this request, the old draft repeated that token. [Width22](../width22.py) pairs a simpler width rule with a learned fallback for precisely this case.

## Runtime contract

After prefill produces the first output token, create a fresh **Width22** for the request. Pass **choose(left)** the remaining generation budget. Start at four lanes. A full four- or eight-lane block earns another attempt at eight. A partial block returns to four. With one or two tokens left, select that exact width. With three or four tokens left, select four and enforce the budget at commit.

* **Positive overlap** keeps the existing longest suffix, most recent tie and periodic copy. Only the history through the current token participates.
* **Zero overlap** starts at the current token. Look it up in **PRIOR**, substituting **DEFAULT** (ID 279) for a missing key. Feed each predicted token back through the same map. Take the first width minus one IDs from **propose(token)**. Even a cycle stops after seven guesses.
* **Scalar** needs no proposal. Record zero overlap.

The model verifies each proposal greedily. Commit through the first mismatch, including the model's correction. Stop at an end marker or the token limit. Discard all later guesses. Report **observe(width, committed, overlap)** with the original suffix length, including zero for fallback. The policy uses the commit count for promotion. It does not interpret an overlap of one as evidence that a long copy will follow.

### GPU representation

Both layouts below implement the same CPU function for token IDs 0 through 151935. The digest covers raw signed 32-bit little-endian integers in increasing source ID order, with no header. For the one-column layout, each result indexes the next lookup. For seven columns, each contiguous row is the result of **propose** in generation order.

| Layout | Bytes | SHA-256 |
| --- | ---: | --- |
| 151936 × 1 | 607,744 | `45124a2fccd50231bf399239e15409637a1d587dac898d6137725e66cf29daac` |
| 151936 × 7 | 4,254,208 | `cdd43b4de16a67a63f12159f81585ac085dc089843399212c39ca281c739b884` |

## Training and data separation

The 128 entries come exclusively from [240 archived v2.0 requests](../results/live.json). Start each request with the set of prefix IDs. Walk adjacent pairs of generated IDs. Count a transition only when its source has not appeared in the prefix or earlier output. Add the source to the seen set after processing the pair. This yields 5,314 examples across 1,164 distinct sources.

Choose the most frequent next ID overall as the default. For each source, choose its most frequent successor, breaking ties by lower ID. Rank nondefault successors by the number of additional correct guesses over the default. Break ties by lower source ID and keep the first 128 pairs. Every retained pair occurred at least four times.

The runtime stores single-token transitions and the default. It receives no case labels, prompt identifiers, answer keys or future output. The archived [v2.1 requests](../results/speed-2.1.json) supplied no training pairs. The two sets share no identical full prefix or full generated sequence, although shorter phrases and task formats can recur. We compared table sizes on v2.1, so it is a development set. The learned transitions may be less useful with other languages, tokenizers or input distributions.

## Development replay

The [offline tests](../test_width22.py) reproduce the old v1 and v2.1 traces for all three passes over 128 requests. Replay chooses the width and draft first, then consumes the archived scalar tokens one by one to simulate verification. Each request contributes once to the estimates below, covering 5,816 tokens after prefill.

| Rule | Dispatches | Width-eight dispatches | Estimated decode time |
| --- | ---: | ---: | ---: |
| v1 | 4,758 | 136 | 12.7914 s |
| v2.1 | 4,755 | 335 | 12.8006 s |
| New width rule alone | 4,758 | 136 | 12.7908 s |
| v2.1 plus fallback | 4,151 | 229 | 11.1688 s |
| New width rule plus fallback | 4,152 | 172 | 11.1663 s |

These are **estimates from archived traces**, using the median [40-token calibration](../results/width-calibration.json) for each width. They exclude prefill, new lookup overhead and changes to the kernels. The fallback accounts for almost all the estimated 12.7% time reduction relative to v1. The width rule alone was slightly slower than v2.1 on the v2.0 training requests. Reducing wide launches does not guarantee a speedup.

With the same new width rule, 64 entries gave 11.3101 s and 256 gave 11.0644 s. The selected 128-entry table trades a small additional potential saving for a smaller set of learned transitions. Real speed and output agreement require separate GPU measurements.

Run `python -B -S test_width22.py -v` from the release root to rebuild the table, check both GPU layouts on CPU, and reproduce the five main comparisons with the Python standard library.
