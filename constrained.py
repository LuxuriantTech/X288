"""Separate accuracy experiment. A greedy grammar can forbid text, but cannot supply an answer."""

from engine import require
import numpy as np
from model.qwen import VOCAB
from live import EOS


def alphabet(tokenizer, allowed):
    result = []
    for char in allowed:
        ids = tokenizer.encode(char, add_special_tokens=False).ids
        require(len(ids) == 1 and tokenizer.decode(ids) == char, "Alphabet must round-trip")
        result.append(ids[0])
    return sorted(result)


def restricted(graph, prefix, allowed, max_chars):
    """Use only the original decoded logits and the task alphabet. No answer key."""
    graph.begin([prefix], max_chars)
    e = graph.e
    graph.goal = None
    sequence = []
    for i in range(max_chars):
        if i:
            graph.graphs[1]()
        candidates = sorted([*allowed, *EOS]) if i else allowed
        logits = e.gpu.read(e.logits, (VOCAB,), np.float32)
        require(np.isfinite(logits[candidates]).all(), "Masked logits")
        best = candidates[int(np.argmax(logits[candidates]))]
        if best in EOS:
            break
        sequence.append(best)
        state = e.state()
        require(state[0] == len(prefix) + i, "Unexpected cursor")
        state[3] = state[16 + state[0]] = best
        e.gpu.write(e.ctl, state)
    e.owner = None
    return sequence
