"""Compare GPU predictions to independent CPU logits, then test free-running generation."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
from device import GPU
from model import qwen
from native import Libraries
from engine import Engine, require
from study import ROOT, SPECS, make_route


def logprob(x):
    y = x.astype(np.float64)
    y -= y.max()
    return y - np.log(np.exp(y).sum())


def metrics(reference, answer, token):
    require(np.isfinite(answer).all(), "Nonfinite GPU prediction")
    p, q = logprob(reference), logprob(answer)
    diff = answer.astype(np.float64) - reference
    return dict(
        token=int(answer.argmax()),
        kl=float(np.sum(np.exp(p) * (p - q))),
        nll=float(-q[token]),
        reference_nll=float(-p[token]),
        rms=float(np.mean(diff**2) ** 0.5),
        overlap=len(set(np.argpartition(-answer, 4)[:5]) & set(np.argpartition(-reference, 4)[:5])),
        max_abs=float(np.max(abs(diff))),
    )


def run(model, files):
    path = ROOT / "oracle/records.json"
    cases = json.loads(path.read_bytes())
    summary = json.loads((ROOT / "oracle/summary.json").read_bytes())
    require(sha256(path.read_bytes()).hexdigest() == summary["records_sha256"], "Record identity")
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 1280, (0, 1, 4, 12))
        data = dict(
            device=gpu.info,
            libraries=lib.info,
            revision=qwen.REVISION,
            reference_sha256=summary["records_sha256"],
            cases={},
        )
        for i, (name, rec) in enumerate(cases.items()):
            prefix, targets = rec["prefix"], rec["targets"]
            logpath = files / (name + ".npy")
            require(
                sha256(logpath.read_bytes()).hexdigest() == rec["logits_sha256"], "Reference file"
            )
            z = np.load(logpath, allow_pickle=False)
            require(
                z.shape == (16, 151936)
                and z.dtype == np.float32
                and z.argmax(axis=1).tolist() == rec["top1"],
                "Reference shape or top choice",
            )
            info = dict(length=len(prefix), results={})
            for method in SPECS:
                route = make_route(method, len(prefix))
                with e.prepare(route, prefix) as req:
                    scores = [
                        metrics(z[j], a, targets[j])
                        for j, a in enumerate(req.score(prefix, targets))
                    ]
                    generation = req.generate(prefix, 64)
                    require(scores[0]["token"] == generation[0], "Teacher/greedy first token")
                    info["results"][method] = dict(scores=scores, greedy=generation)
            data["cases"][name] = info
            print(
                name,
                [
                    sum(x["token"] == t for x, t in zip(u["scores"], rec["top1"]))
                    for u in info["results"].values()
                ],
                flush=True,
            )
        return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--oracle-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.parent.mkdir(exist_ok=True, parents=True)
    result = run(qwen.load(args.model_dir), args.oracle_dir)
    args.out.write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
