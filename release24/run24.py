"""Guarded v2.4 measurement launcher. One phase per process and per quiet interval."""

import argparse
import json
from pathlib import Path
import sys
import os

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STUDY = ROOT / "studies/context24"
sys.path[:0] = [str(HERE), str(ROOT), str(STUDY)]
from idle24 import Guard


def launch(args, guard):
    if args.phase in ("training", "extended"):
        import training24

        output = args.folder / (args.phase + ".json")
        sys.argv = [
            "training24.py",
            "--out",
            str(output),
            "--scratch",
            str(args.scratch),
            "--monitor",
            args.monitor,
            "--steps",
            str(1280 if args.phase == "extended" else 640),
        ]
        training24.main(boundary=lambda seed, arm, phase: guard.sample())
        return
    if os.environ.get("X288_SIZE") != "8B" or args.model_dir is None:
        raise ValueError("Set X288_SIZE=8B and supply a verified model directory")
    import live

    original = live.complete

    def measured(*a, **kw):
        guard.poll()
        return original(*a, **kw)

    live.complete = measured
    try:
        if args.phase == "replication":
            import bench24

            args.out = args.folder / "inference.json"
            bench24.run(args)
        elif args.phase == "long":
            import long24

            long24.run(args, guard)
        elif args.phase == "prefix":
            import prefix24

            prefix24.run(args, guard)
        else:
            import campaign24

            campaign24.run(args, guard)
    finally:
        live.complete = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "phase", choices=["replication", "inference", "prefix", "long", "training", "extended"]
    )
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--monitor", required=True)
    parser.add_argument("--wait", action="store_true")
    parser.add_argument(
        "--with-prefix",
        action="store_true",
        help="Run the document check after independent inference on the same resident model",
    )
    parser.add_argument("--no-tail", action="store_true")
    args = parser.parse_args()
    if args.phase in ("training", "extended") and args.scratch is None:
        parser.error("Training requires an external scratch directory")
    if args.folder.exists() and any(args.folder.iterdir()):
        parser.error("Use an empty folder for each phase")
    args.folder.mkdir(exist_ok=True, parents=True)
    print("Checking for an idle GPU", args.phase, flush=True)
    with Guard(args.monitor, args.wait) as guard:
        print("Admitted", guard.started, flush=True)
        launch(args, guard)
    evidence = dict(phase=args.phase, **guard.record)
    (args.folder / "idle.json").write_text(
        json.dumps(evidence, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
    print("Complete", args.phase, evidence["checks"], "process checks", flush=True)


if __name__ == "__main__":
    main()
