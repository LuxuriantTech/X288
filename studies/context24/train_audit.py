"""Standard-library audit and versioned, reproducible byte sampler for train24."""

import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
TRAIN = """docs/CONTROLLER.md docs/COACH22.md docs/DRAFT23.md docs/METHODS.md
docs/PERFORMANCE.md docs/WIDTH22.md docs/EXPERIMENT22.md docs/EXPERIMENT23.md
backend.py cache23.py coach22.py constrained.py controller.py device.py draft23.py
engine.py generate.py live.py meter.py native.py policy.py retrieval.py shape.py
wide.py width22.py trace22.py trace23.py tokens21.py tokens22.py tokens23.py
decode.cu project23.cu resident.cu reuse.cu verify22.cu verify23.cu
rtl/check_commit.py rtl/check_stop23.py rtl/verify.py""".split()
VALID = "docs/PROJECT23.md hardware/README.md serve.py adaptive.py".split()
BATCH, CONTEXT, STEPS, WIDTH, HEADS, DEPTH = 8, 256, 640, 320, 5, 6
PARAMS = WIDTH * (512 + CONTEXT + 2 + DEPTH * (12 * WIDTH + 4))
TENSORS = 5 + DEPTH * 8
ORDERS = ("AB", "BA", "BA", "AB")
SEEDS = (2401, 2402, 2403, 2404)
CONFIG = dict(
    batch=BATCH,
    context=CONTEXT,
    steps=STEPS,
    width=WIDTH,
    heads=HEADS,
    depth=DEPTH,
    parameters=PARAMS,
    tensors=TENSORS,
    vocab=256,
    optimizer="AdamW",
    lr=0.0004,
    weight_decay=0.01,
    precision="bf16-autocast",
    A="explicit+foreach",
    B="sdpa+fused",
    tolerance_nats=0.05,
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def corpus():
    train = {p: (ROOT / p).read_bytes() for p in TRAIN}
    valid = {p: (ROOT / p).read_bytes() for p in VALID}
    require(
        len(set([*train.values(), *valid.values()])) == len(TRAIN) + len(VALID),
        "duplicate document",
    )
    manifest = {
        p: dict(bytes=len(data), sha256=digest(data), split="train" if p in train else "valid")
        for p, data in {**train, **valid}.items()
    }
    # Windows stay within documents. Holdout targets never overlap one another.
    val = []
    for data in valid.values():
        for i in range(0, len(data) - CONTEXT, CONTEXT):
            window = data[i : i + CONTEXT + 1]
            if not any(window in doc for doc in train.values()) and window not in val:
                val.append(window)
    require(len(val) >= 64, "insufficient unique held-out windows")
    return list(train.values()), b"".join(val), manifest


def sample(train, seed):
    rng = random.Random(seed)
    sizes = [len(d) - CONTEXT for d in train]
    documents = rng.choices(train, weights=sizes, k=STEPS * BATCH)
    out = bytearray()
    for doc in documents:
        i = rng.randrange(len(doc) - CONTEXT)
        out.extend(doc[i : i + CONTEXT + 1])
    return bytes(out)


def positive(x):
    return type(x) in (float, int) and math.isfinite(x) and x > 0


def verify(report):
    require(report["schema"] == "x288-training-24" and report["config"] == CONFIG, "protocol")
    require(
        all(
            isinstance(report[k], str) and report[k].strip()
            for k in ("torch", "cuda", "gpu", "driver", "python")
        ),
        "environment",
    )
    require(
        positive(report["setup_seconds"]) and positive(report["campaign_seconds"]),
        "campaign duration",
    )
    train, val, manifest = corpus()
    require(
        digest(json.dumps(manifest, sort_keys=True).encode())
        == "af699ecf21f5ad087958b75890383df5d980670f6767845c4c0d722abf83260c",
        "source revision",
    )
    require(report["corpus"] == manifest and report["validation_sha256"] == digest(val), "corpus")
    val_tokens = len(val) // (CONTEXT + 1) * CONTEXT
    require(report["val_tokens"] == val_tokens, "validation denominator")
    pairs = report["pairs"]
    require(len(pairs) == len(SEEDS), "incomplete campaign")
    tokens = BATCH * STEPS * CONTEXT
    speeds, savings, deltas, peaks, initial = [], [], [], [], []
    arms = {"A": [], "B": []}
    starts = set()
    last_mj = 0
    elapsed = report["setup_seconds"]
    for pair, seed, order in zip(pairs, SEEDS, ORDERS):
        require(
            pair["seed"] == seed and [x["arm"] for x in pair["runs"]] == list(order), "pair order"
        )
        expected = digest(sample(train, seed))
        for run in pair["runs"]:
            require(run["batches_sha256"] == expected, "different training batches")
            require(run["steps_min"] == run["steps_max"] == STEPS, "optimizer budget")
            require(
                run["changed"] == run["gradients"] == run["trainable"] == TENSORS,
                "parameter coverage",
            )
            require(run["parameters"] == PARAMS, "model size")
            for key in ("initial_sha256", "final_sha256", "checkpoint_sha256"):
                h = run[key]
                require(len(h) == 64 and len(bytes.fromhex(h)) == 32, "invalid hash")
            require(
                run["initial_sha256"] != run["final_sha256"] == run["reload_sha256"],
                "checkpoint weights",
            )
            require(
                run["val_nll"] == run["reload_nll"] < run["initial_nll"], "validation or reload"
            )
            require(
                len(run["losses"]) == STEPS and all(map(positive, run["losses"])), "training loss"
            )
            for key in (
                "seconds",
                "peak_bytes",
                "val_nll",
                "initial_nll",
                "checkpoint_seconds",
                "validation_seconds",
                "complete_seconds",
                "start_mj",
                "end_mj",
            ):
                require(positive(run[key]), key)
            require(
                run["complete_seconds"]
                >= run["seconds"] + run["validation_seconds"] + run["checkpoint_seconds"],
                "duration",
            )
            require(
                type(run["start_mj"]) is int
                and type(run["end_mj"]) is int
                and run["start_mj"] >= last_mj,
                "cumulative meter order",
            )
            require(
                all(type(run[k]) is int and 0 <= run[k] <= 150 for k in ("start_c", "end_c")),
                "temperature",
            )
            last_mj = run["end_mj"]
            elapsed += run["complete_seconds"]
            energy = (run["end_mj"] - run["start_mj"]) / 1000
            require(energy > 0, "counter")
            peaks.append(run["peak_bytes"])
            arms[run["arm"]].append(
                (
                    tokens / run["seconds"],
                    energy * 1000 / tokens,
                    run["val_nll"],
                    run["seconds"],
                    run["complete_seconds"],
                )
            )
        a, b = pair["runs"]
        require(
            a["initial_sha256"] == b["initial_sha256"] and a["initial_nll"] == b["initial_nll"],
            "initial state",
        )
        starts.add(a["initial_sha256"])
        initial.append(a["initial_nll"])
        ref, fast = arms["A"][-1], arms["B"][-1]
        speeds.append(fast[0] / ref[0])
        savings.append(100 * (1 - fast[1] / ref[1]))
        deltas.append(fast[2] - ref[2])
    require(len(starts) == len(SEEDS), "repeated initialization")
    require(report["campaign_seconds"] >= elapsed, "campaign shorter than its components")
    med = statistics.median
    summary = dict(
        parameters=PARAMS,
        tensors=TENSORS,
        steps=STEPS,
        batch=BATCH,
        context=CONTEXT,
        tokens=tokens,
        pairs=len(SEEDS),
        train_bytes=sum(map(len, train)),
        val_tokens=val_tokens,
        initial_nll=med(initial),
        delta_nll=med(deltas),
        max_delta_nll=max(deltas),
        quality_pass=max(deltas) <= CONFIG["tolerance_nats"],
        speedup=med(speeds),
        speedup_min=min(speeds),
        speedup_max=max(speeds),
        energy_saving_pct=med(savings),
        energy_saving_min_pct=min(savings),
        energy_saving_max_pct=max(savings),
        speed_wins=sum(s > 1 for s in speeds),
        energy_wins=sum(s > 0 for s in savings),
        peak_mib=max(peaks) / 2**20,
    )
    for arm, name in (("A", "baseline"), ("B", "optimized")):
        for i, key in enumerate(("tps", "j_per_ktok", "nll", "seconds", "complete_seconds")):
            summary[name + "_" + key] = med(row[i] for row in arms[arm])
    return summary


if __name__ == "__main__":
    print(json.dumps(verify(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), indent=2))
