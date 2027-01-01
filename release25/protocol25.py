"""Frozen workloads and paired order for fresh v2.4 vs v2.5 comparisons."""

from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "release24"), str(ROOT / "studies/context24")]

import bench24
import source24
import long24

CAPACITY = 8464
LIMIT = 48
SEED = 250125
LENGTHS = {"structured": (1024, 2048), "source": (2048,), "long": (4096, 8192)}
ROUNDS = {name: 2 for name in LENGTHS}
ARMS = ("v24", "v25")


def inputs():
    source = {
        "structured": bench24.load_inputs()["prefixes"],
        "source": source24.load_inputs()["prefixes"],
        "long": {key: row["ids"] for key, row in long24.frozen().items()},
    }
    return {
        name: {key: ids for key, ids in cases.items() if len(ids) in LENGTHS[name]}
        for name, cases in source.items()
    }


def schedule():
    """Each length occupies complementary positions. Each method goes first once."""
    tasks = inputs()
    design = [
        ("structured", 1024),
        ("long", 8192),
        ("source", 2048),
        ("long", 4096),
        ("structured", 2048),
    ]
    for r in range(2):
        rng = random.Random(SEED + r)
        for i in range(len(design)) if r == 0 else reversed(range(len(design))):
            group, n = design[i]
            order = sorted(k for k, ids in tasks[group].items() if len(ids) == n)
            rng.shuffle(order)
            for arm in ARMS if (r + i) % 2 == 0 else ARMS[::-1]:
                yield group, n, r, arm, order
