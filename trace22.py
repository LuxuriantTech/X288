"""Replay causal decoding decisions from recorded token IDs without a GPU.

The supplied outputs stand in for the verifier's predictions on the accepted
path. Independent scalar parity must be checked separately.
"""

from controller import Controller
from width22 import Width22, propose

EOS = (151643, 151645)
MODES = ("scalar", "v1", "adaptive", "width", "prior", "vector")


def _draft(history, width, use_prior):
    """Longest suffix, ties to the latest earlier match, then periodic copying."""
    if width == 1:
        return 0, []
    cur = len(history) - 1
    best, end = 0, None
    for i in range(cur - 1, -1, -1):
        if history[i] != history[cur]:
            continue
        size = 1
        while size < 24 and size <= i and history[i - size] == history[cur - size]:
            size += 1
        if size > best:
            best, end = size, i
            if best == 24:
                break
    if not best:
        candidates = propose(history[cur]) if use_prior else [history[cur]] * (width - 1)
        return 0, candidates[: width - 1]
    return best, [history[end + 1 + j % (cur - end)] for j in range(width - 1)]


def verify(prefix, ids, trace, mode, limit=48):
    """Verify one stop-aware request and count dispatches after prefill."""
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
    policy = Controller() if mode == "adaptive" else Width22()
    use_prior = mode in ("prior", "vector")
    hot = False
    fallback_calls = fallback_extra = 0
    for step in trace:
        if (
            pos >= len(ids)
            or not isinstance(step, (list, tuple))
            or len(step) != 3
            or any(type(x) is not int for x in step)
        ):
            raise ValueError("Unexpected or malformed dispatch")
        width, committed, overlap = step
        left = limit - pos  # The eventual EOS position is unknown to the controller.
        if mode == "scalar":
            expected = 1
        elif mode == "v1":
            expected = min(8 if hot else 4, 8 if left > 4 else 4 if left > 2 else 2)
        else:
            expected = policy.choose(left)
        if width != expected:
            raise ValueError("Incorrect width")
        size, draft = _draft(history, width, use_prior)
        if overlap != size:
            raise ValueError("Incorrect suffix length")

        # Each match earns one more prediction. The last lane has no draft,
        # and a mismatching prediction is itself committed as a correction.
        count = 0
        while count < width and pos + count < len(ids):
            token = ids[pos + count]
            count += 1
            if token in EOS or count == width or token != draft[count - 1]:
                break
        if committed != count:
            raise ValueError("Incorrect commit length")
        if use_prior and width > 1 and not size:
            fallback_calls += 1
            fallback_extra += count - 1
        if mode not in ("scalar", "v1"):
            policy.observe(width, count, size)
        hot = count == width
        history.extend(ids[pos : pos + count])
        pos += count
    if pos != len(ids):
        raise ValueError("Missing dispatch")
    return dict(calls=len(trace), fallback_calls=fallback_calls, fallback_extra=fallback_extra)
