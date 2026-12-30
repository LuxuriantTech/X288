"""Independent, standard-library reconstruction of the GPU prompt lookup and commit decisions."""

from hashlib import sha256
import struct

VOCAB = 151936


def check(ok, why):
    if not ok:
        raise ValueError(why)


def ids_ok(tokens, count):
    return len(tokens) == count and all(type(x) is int and 0 <= x < VOCAB for x in tokens)


def digest(tokens):
    return sha256(struct.pack("<%di" % len(tokens), *tokens)).hexdigest()


def lookup(prefix, b):
    # Work backwards by suffix length, then use the latest match.
    end = len(prefix) - 1
    k = min(24, end)
    best, offset = 0, -1
    for j in range(end - 1, -1, -1):
        if prefix[j] != prefix[end]:
            continue
        n = 1
        while n <= j and n < k and prefix[j - n] == prefix[end - n]:
            n += 1
        if n > best:
            best, offset = n, j
            if best == k:
                break
    seed = prefix[offset + 1 :] if best else prefix[-1:]
    return best, [seed[i % len(seed)] for i in range(b - 1)]


def trials(prefix, ids, trace, mode="auto"):
    # The first output comes from prompt evaluation. Future IDs are labels for
    # verifying the proposed span and never participate in the lookup itself.
    limit = len(ids)
    history = prefix + [ids[0]]
    used = 1
    hot = False
    misses = 0
    for b, count, length in trace:
        left = limit - used
        check(left > 0, "Trace after horizon")
        if mode == "auto" and len(prefix) >= 4096 and misses >= 4:
            check((b, count, length) == (1, min(6, left), 0), "Scalar fallback")
            history.extend(ids[used : used + count])
            used += count
            misses = 0
            continue
        width = mode
        if mode == "auto":
            width = 8 if hot else (2 if len(prefix) >= 4096 else 4)
            width = min(width, 8 if left > 4 else (4 if left > 2 else 2))
        check(b == width and b in (2, 4, 8), "Verifier width")
        match, guesses = lookup(history, b)
        check(length == match, "Longest suffix")
        n = 1
        while n < b and n < left and guesses[n - 1] == ids[used + n - 1]:
            n += 1
        check(n == count, "Commit past first mismatch or truncated too soon")
        yield b, left, guesses, ids[used : used + n]
        history.extend(ids[used : used + n])
        hot = n == b
        misses = misses + 1 if n == 1 else 0
        used += n
    check(used == limit, "Incomplete trace")
