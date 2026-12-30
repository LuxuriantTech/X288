"""Offline v2.3 trace replay. Compare outputs with scalar separately.

Only the accepted history is passed to the proposal rule. A trace does not
contain the model logits, so its IDs stand in for the verifier's predictions.
"""

import draft23
from trace22 import EOS, _draft
from width22 import Width22

MODES = ("scalar", "v1", "vector", "draft", "nova")


def _proposals(history, width, mode):
    # Reuse the archived CPU suffix search and v2.2 vector prior. The new
    # table can replace a one-token match without changing recorded overlap.
    overlap, guesses = _draft(history, width, mode == "vector")
    if mode in ("draft", "nova") and width > 1:
        proposal = draft23.propose(history, overlap)
        if proposal is not None:
            return overlap, proposal[: width - 1], overlap == 1
        if not overlap:
            raise ValueError("Missing zero-overlap proposal")
    return overlap, guesses, False


def verify(prefix, ids, trace, mode, limit=48):
    """Validate stop-aware dispatches, counting zero-match and override work separately."""
    if mode not in MODES or type(limit) is not int or limit < 1:
        raise ValueError("Invalid mode or generation budget")
    for tokens in (prefix, ids):
        if (
            not isinstance(tokens, (list, tuple))
            or not tokens
            or any(type(x) is not int or not 0 <= x < 151936 for x in tokens)
        ):
            raise ValueError("Invalid token sequence")
    if (
        len(ids) > limit
        or any(x in EOS for x in ids[:-1])
        or (len(ids) < limit and ids[-1] not in EOS)
    ):
        raise ValueError("Invalid stopping point")
    if not isinstance(trace, (list, tuple)):
        raise ValueError("Invalid trace")

    history = list(prefix) + [ids[0]]
    pos = 1
    policy = Width22()
    hot = False
    stats = dict(
        calls=len(trace), fallback_calls=0, fallback_extra=0, override_calls=0, override_extra=0
    )
    for step in trace:
        if (
            pos >= len(ids)
            or not isinstance(step, (list, tuple))
            or len(step) != 3
            or any(type(x) is not int for x in step)
        ):
            raise ValueError("Unexpected or malformed dispatch")
        width, committed, overlap = step
        left = limit - pos
        if mode == "scalar":
            expected = 1
        elif mode == "v1":
            expected = min(8 if hot else 4, 8 if left > 4 else 4 if left > 2 else 2)
        else:
            expected = policy.choose(left)
        if width != expected:
            raise ValueError("Incorrect width")
        size, guesses, override = _proposals(history, width, mode)
        if overlap != size:
            raise ValueError("Incorrect suffix length")

        # A match earns one more prediction unless it ends the request. The
        # last lane has no corresponding draft. A correction still commits.
        count = 0
        while count < width and pos + count < len(ids):
            token = ids[pos + count]
            count += 1
            if token in EOS or count == width or token != guesses[count - 1]:
                break
        if committed != count:
            raise ValueError("Incorrect commit length")
        if mode not in ("scalar", "v1"):
            policy.observe(width, count, size)
            if width > 1 and not size:
                stats["fallback_calls"] += 1
                stats["fallback_extra"] += count - 1
            if override:
                stats["override_calls"] += 1
                stats["override_extra"] += count - 1
        hot = count == width
        history.extend(ids[pos : pos + count])
        pos += count
    if pos != len(ids):
        raise ValueError("Missing dispatch")
    return stats
