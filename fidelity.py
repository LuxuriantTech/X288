"""Whole-vocabulary numerical check and unforced greedy continuation comparisons."""

from pathlib import Path
import argparse, json
from hashlib import sha256
import numpy as np
from device import GPU
from native import Libraries
from engine import Engine, require
from model import qwen
from quality import metrics
from study import ROOT, make_route
from wide import Program


def digest(a):
    return sha256(a.tobytes(order="C")).hexdigest()


def fixed(op, prefix, targets, width):
    # This is the only mode in which the verifier can see supplied targets.
    # Position zero is the final prompt logit. Discard the extra final row.
    e = op.e
    g = e.gpu
    require(len(targets) == 16 and len(prefix) + 16 <= e.cap, "Unexpected teacher input")
    e.init(prefix, targets)
    op.prefills[0]()
    rows = [g.read(e.logits, (1, 151936))]
    for _ in range(16 // width):
        op.graphs[width]()
        rows.append(g.read(e.logits, (width, 151936)))
    require(e.state()[0] == len(prefix) + 16, "Teacher cursor")
    return np.concatenate(rows)[:16]


def verify(w, reference):
    rec = ROOT / "oracle/records.json"
    records = json.loads(rec.read_bytes())
    with GPU() as g, Libraries(g) as l:
        engine = Engine(l, w, 1280, (12, 4), lanes=8)
        out = dict(
            revision=qwen.REVISION,
            device=g.info,
            libraries=l.info,
            records_sha256=sha256(rec.read_bytes()).hexdigest(),
            cases={},
        )
        for name, case in records.items():
            src = reference / (name + ".npy")
            require(
                sha256(src.read_bytes()).hexdigest() == case["logits_sha256"],
                "Reference file changed",
            )
            z = np.load(src, allow_pickle=False)
            require(
                z.shape == (16, 151936) and z.argmax(axis=1).tolist() == case["top1"], "Reference"
            )
            p, t = case["prefix"], case["targets"]
            results = out["cases"][name] = {}
            for route in ["w12kv8", "w4kv6"]:
                with Program(engine, make_route(route, len(p)), len(p), (2, 4, 8)) as op:
                    control = fixed(op, p, t, 1)
                    seq = op.execute([p], 64, 1)["ids"][0]
                    trials = {}
                    for b in (2, 4, 8):
                        test = fixed(op, p, t, b)
                        delta = np.abs(control - test)
                        trials[str(b)] = dict(
                            sha256=digest(test),
                            different_bits=int(
                                np.count_nonzero(control.view("u4") != test.view("u4"))
                            ),
                            different_top=int(
                                np.count_nonzero(control.argmax(1) != test.argmax(1))
                            ),
                            max_abs=float(delta.max()),
                        )
                    gens = {}
                    for b in (2, 4, 8, "auto"):
                        result = op.execute([p], 64, b)
                        gens[str(b)] = dict(ids=result["ids"][0], trace=result["trace"])
                    results[route] = dict(
                        ids=seq,
                        sha256=digest(control),
                        trials=trials,
                        generations=gens,
                        scores=[metrics(z[j], control[j], t[j]) for j in range(len(t))],
                    )
            print(
                name,
                [
                    (
                        k,
                        [x["different_bits"] for x in v["trials"].values()],
                        sum(x["ids"] == v["ids"] for x in v["generations"].values()),
                    )
                    for k, v in results.items()
                ],
                flush=True,
            )
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--oracle-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    data = verify(qwen.load(a.model_dir), a.oracle_dir)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
