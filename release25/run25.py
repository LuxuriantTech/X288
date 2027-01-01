"""Run one X288 v2.5 experiment after the GPU and process preflight."""

import argparse
import json
from pathlib import Path
import sys
import os

import protocol25  # noqa: F401 - establish the verified release import paths
from idle25 import Guard


def run(args, guard):
    if args.phase in ("training", "extended"):
        import training25

        sys.argv = [
            "training25.py",
            "--out",
            str(args.folder / (args.phase + ".json")),
            "--scratch",
            str(args.scratch),
            "--monitor",
            args.monitor,
            "--steps",
            "1280" if args.phase == "extended" else "640",
        ]
        training25.main(boundary=lambda *_: guard.sample())
        return
    if os.environ.get("X288_SIZE") != "8B":
        raise ValueError("Set X288_SIZE=8B")
    from campaign24 import save

    if args.phase == "calibrate":
        import decode25

        save(args.folder / "calibrate.json", decode25.calibrate(guard))
    else:
        import campaign25

        campaign25.measure(args, guard)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=("training", "extended", "calibrate", "inference"))
    p.add_argument("--model-dir", type=Path)
    p.add_argument("--scratch", type=Path)
    p.add_argument("--folder", type=Path, required=True)
    p.add_argument("--monitor", required=True)
    p.add_argument("--also-monitor", action="append", default=[])
    p.add_argument("--wait", action="store_true")
    args = p.parse_args()
    if args.phase in ("training", "extended") and not args.scratch:
        p.error("Training requires an external scratch directory")
    if args.phase == "inference" and not args.model_dir:
        p.error("A verified Qwen3-8B directory is required")
    if args.folder.exists() and any(args.folder.iterdir()):
        p.error("Specify an empty directory")
    args.folder.mkdir(exist_ok=True, parents=True)
    print("Waiting for quiet GPU", args.phase, flush=True)
    with Guard(args.monitor, args.wait, args.also_monitor) as guard:
        print("Admitted", guard.started, flush=True)
        run(args, guard)
    record = dict(phase=args.phase, **guard.record)
    (args.folder / "idle.json").write_text(
        json.dumps(record, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
    print("Complete", args.phase, guard.checks, "checks", flush=True)
