"""Build the frozen v2.3 proposal table from earlier archived greedy traffic."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct

# Explicit input list. Do not glob results or include runs from the current release.
_FILES = (
    ("live.json", "d7746fb1e5a245b8f86745335c5b3d5e6de3ee4df8d019203028044995f0fec9"),
    ("speed-2.1.json", "31ed25a0376be654d4b02e05d2f2ac15824e3345ca7d17bee5745129d31e9a50"),
    ("traffic22-0.6B.json", "07256d1d133124af1adc75e15c7c9479001766c9b8b7b7d2253936eda1b9493f"),
    ("traffic22-1.7B.json", "8deb3016cfd9e2fa7b1245d0b8eecd29954b86bf61a6f86f8d16a01ce6334d42"),
    ("traffic22-4B.json", "13f36e375ce110017e8cb664145224ffc481ec0eec637276f0761ed3281eff8b"),
)
_ROOT = Path(__file__).resolve().parent / "results"
_ROW = struct.Struct("<10I")


def _records(shipping):
    """Use one scalar continuation per request and model, never repeated timing trials."""
    for name, digest in _FILES if shipping else _FILES[:2]:
        raw = (_ROOT / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected training archive: {name}")
        data = json.loads(raw)
        if name == "live.json":
            for row in data["rows"]:
                yield row["prefix"], row["ids"]
        elif name == "speed-2.1.json":
            for row in data["rows"].values():
                yield row["prefix"], row["scalar"]["ids"]
        else:
            for k, prefix in data["prefixes"].items():
                yield prefix, data["scalar"][k]["ids"]


def _match(mapping, history):
    key = tuple(history[-3:])
    while key not in mapping:
        key = key[1:]
    return key


def _fit(records):
    counts = defaultdict(Counter)
    for prefix, ids in records:
        seen = set(prefix)
        context = tuple(prefix[-2:])
        for token, target in zip(ids, ids[1:]):
            context = (*context[-2:], token)
            # Specialize the shorter backoffs to the no-match regime.
            if token not in seen:
                counts[()][target] += 1
                counts[(token,)][target] += 1
            if len(context) >= 2:
                counts[context[-2:]][target] += 1
            if len(context) == 3:
                counts[context][target] += 1
            seen.add(token)

    choices = {}
    for key, freq in counts.items():
        shorter = counts.get(key[1:], {})
        target = min(freq, key=lambda x: (-freq[x], -shorter.get(x, 0), x))
        override = len(key) >= 2 and freq[target] >= 3 and 3 * freq[target] >= sum(freq.values())
        choices[key] = (target, override)

    rows = {}
    for key, (_, override) in choices.items():
        history = key
        guesses = []
        for _ in range(7):
            token = choices[_match(choices, history)][0]
            guesses.append(token)
            history = (*history[-2:], token)
        rows[key] = (override, tuple(guesses))
    return rows


@lru_cache(maxsize=1)
def _table():
    return _fit(_records(True))


def propose(history, overlap):
    """Return seven draft IDs or None to preserve the local suffix copy."""
    if type(overlap) is not int or not 0 <= overlap <= 24 or len(history) == 0:
        raise ValueError("Expected accepted history and an overlap in 0..24")
    if overlap >= 2:
        return None
    table = _table()
    override, guesses = table[_match(table, history)]
    return list(guesses) if not overlap or override else None


def _pack(key):
    value = 0
    for token in key:
        value = (value << 18) | (token + 1)
    return value


@lru_cache(maxsize=1)
def gpu_table():
    """Sorted 40-byte rows. Low and high key words, override flag, seven IDs."""
    rows = sorted((_pack(key), flag, ids) for key, (flag, ids) in _table().items())
    return b"".join(_ROW.pack(key & 0xFFFFFFFF, key >> 32, flag, *ids) for key, flag, ids in rows)
