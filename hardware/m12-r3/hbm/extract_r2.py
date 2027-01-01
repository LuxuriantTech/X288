"""Optional provenance check. Run with the path to the released M12 R2 study."""
import argparse
import csv
from pathlib import Path


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def extract(root):
    # Reconstruct the four die-local views from a single template at 1 nm precision.
    ref = {}
    seen = set()
    for row in read(root / "die/floorplan.csv"):
        q, name = int(row["die"][1:]), row["name"]
        x, y, w, h, gx, gy = (float(row[k]) * 1000 for k in ("x", "y", "w", "h", "package_x_mm", "package_y_mm"))
        if abs(x + (-23000 if q % 2 == 0 else 1000) - gx) > 1e-5 or abs(y + (1000 if q < 2 else -21000) - gy) > 1e-5:
            raise ValueError("R2 package translation")
        bounds = [x, y, x+w, y+h]
        if q % 2:
            bounds[0], bounds[2] = 22000-x-w, 22000-x
        if q >= 2:
            bounds[1], bounds[3] = 20000-y-h, 20000-y
        entry = dict(name=name, **dict(zip(("x0_nm", "y0_nm", "x1_nm", "y1_nm"), map(lambda v: round(v*1000), bounds))))
        if (q, name) in seen or ref.setdefault(name, entry) != entry:
            raise ValueError(f"R2 asymmetry {q} {name}")
        seen.add((q, name))
    if seen != {(q, n) for q in range(4) for n in ref}:
        raise ValueError("R2 coverage")
    yield "template.csv", list(ref.values())
    for file in ("die/package.csv", "die/interfaces.csv", "escape/stacks.csv"):
        yield Path(file).name, read(root / file)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("study", type=Path)
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    for filename, rows in extract(args.study):
        path = Path(__file__).parent / "r2" / filename
        if args.write:
            with path.open("w", newline="", encoding="utf-8") as f:
                out = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
                out.writeheader()
                out.writerows(rows)
        if read(path) != [{k: str(v) for k,v in row.items()} for row in rows]:
            raise ValueError(filename)
        print(filename, len(rows), "match R2")
