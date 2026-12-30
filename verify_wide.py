"""GPU checks for causality, overlapping histories, boundaries and graph ownership."""

from dataclasses import replace
from pathlib import Path
import argparse, json
from device import GPU
from engine import Engine, require
from model import qwen
from native import Libraries
from replay import trials, digest
from study import make_route, ROOT
from wide import Program


def rejected(fn):
    try:
        fn()
    except ValueError:
        return 1
    raise AssertionError("Invalid input accepted")


def verify(w):
    rows = []
    bad = 0
    cases = json.loads((ROOT / "holdout/inputs.json").read_bytes())
    inputs = [r["prefix"][:128] for r in cases.values()]
    with GPU() as g, Libraries(g) as l:
        engine = Engine(l, w, 176, (12, 4), lanes=8, storage="k16v8")
        for r in ["w12kv8", "w4kv6"]:
            rt = make_route(r, 128)
            p = inputs[0]
            with Program(engine, rt, 128, (2, 4, 8)) as wide, Program(engine, rt, 128) as other:
                for n, count in enumerate([1, 2, 3, 4, 5, 7, 8, 9, 16, 17, 31, 42]):
                    prefix = inputs[n]
                    base = other.execute([prefix], count, 1)["ids"][0]
                    for b in (2, 4, 8, "auto"):
                        result = wide.execute([prefix], count, b)
                        require(result["ids"][0] == base, "Tail drift")
                        list(trials(prefix, base, result["trace"], b))
                    rows.append(dict(route=r, outputs=count, sha256=digest(base)))
                bad += rejected(lambda: wide.begin([p], 43))
                bad += rejected(lambda: wide.begin([p], 0))
                bad += rejected(lambda: wide.begin([p], True))
                bad += rejected(lambda: wide.begin([p[:-1]], 4))
                bad += rejected(lambda: wide.begin([p, p], 4))
                bad += rejected(lambda: wide.begin([p[:-1] + [151936]], 4))
                bad += rejected(lambda: wide.begin([[-1] + p[1:]], 4))
                wide.begin([p], 9)
                other.execute([inputs[-1]], 9, 1)
                bad += rejected(lambda: wide.decode("auto"))
                bad += rejected(lambda: wide.finish(9))
                # Exercise a completely overlapping token history and the final padded window.
                for periodic in ([11] * 128, [10, 20] * 64):
                    first = wide.execute([periodic], 42, "auto")
                    require(
                        first["ids"] == other.execute([periodic], 42, 1)["ids"],
                        "Overlapping history",
                    )
                    list(trials(periodic, first["ids"][0], first["trace"]))
            bad += rejected(lambda: wide.execute([p], 9, "auto"))
        r = replace(make_route("w12kv8", 4), splits=4)
        with Program(engine, r, 4, (2, 4, 8)) as op:
            require(
                op.execute([[1, 2, 1, 2]], 15, "auto")["ids"]
                == op.execute([[1, 2, 1, 2]], 15, 1)["ids"],
                "Short prefix",
            )
        return dict(
            device=g.info,
            trials=rows,
            tail_comparisons=len(rows) * 4,
            overlap=4,
            short=1,
            rejections=bad,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    report = verify(qwen.load(a.model_dir))
    print(report["tail_comparisons"], "tail checks", report["rejections"], "guard checks")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
