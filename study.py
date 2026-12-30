"""Frozen comparison matrix and synthetic timing inputs. No optional dependencies."""

import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
LENGTHS = (128, 1024, 4096, 16384)
SEEDS = (9121, 9122, 9123)
STEPS = 64
ROUNDS = 7
SPECS = {
    "dense": (0, "cudnn"),
    "local": (0, "fp16"),
    "kv6": (0, "k8v6"),
    "kv8": (0, "k16v8"),
    "w12": (12, "cudnn"),
    "w12kv8": (12, "k16v8"),
    "w8": (1, "cudnn"),
    "w8kv6": (1, "k8v6"),
    "w8kv8": (1, "k16v8"),
    "w4kv6": (4, "k8v6"),
}


def make_route(name, n, geometry=None):
    from engine import Route

    if name not in SPECS:
        raise KeyError(name)
    if geometry is None:
        geometry = json.loads((ROOT / "results/tuning.json").read_bytes())["weights"]
    w, kv = SPECS[name]
    vec, block = geometry[str(w)]["selected"] if w else (0, 128)
    splits = min(128, 32 if n <= 256 else (64 if n <= 1024 else 128))
    return Route(name, w, kv, vec, shared=2, splits=splits, threads=block)


def timing_ids(tok, n):
    # This fixture is independent of every quality input and tuning input.
    unit = (
        "Station records are stored in chronological order. Each observation contains a date, "
        "a sensor identifier, a temperature and the name of the observer. The next report "
        "describes how the team separated the morning and evening readings. "
    )
    prompt = tok.encode(unit).ids
    tail = tok.encode("Write a concise description of the observation procedure. First,").ids
    return (prompt * (n // len(prompt) + 1))[: n - len(tail)] + tail


def ranges(values):
    return [min(values), median(values), max(values)]
