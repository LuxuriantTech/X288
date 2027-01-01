"""Read the pinned P06 board, project substrate boxes over U1 and count component origins."""

import hashlib
import json
from pathlib import Path
import re
import sys
from geometry import SPECS, HERE


def inspect(board):
    raw = Path(board).read_bytes()
    text = raw.decode("utf-8")
    rects = re.findall(
        r'(?ms)^\t\(gr_rect\s+\(start ([-.\d ]+)\)\s+\(end ([-.\d ]+)\).*?\(layer "([^"]+)"\)', text
    )
    edges = [
        tuple(map(float, (a + " " + b).split())) for a, b, layer in rects if layer == "Edge.Cuts"
    ]
    assert edges == [(40, 35, 168, 235)]
    poses = {}
    for segment in text.split('\n\t(footprint "')[1:]:
        part = segment.split("\n\t)")[0]
        layer = re.search(r'\n\t\t\(layer "(.*?)"\)', part).group(1)
        x, y, *_ = map(float, re.search(r"\n\t\t\(at ([-.\d ]+)\)", part).group(1).split())
        ref = re.search(r'\(property "Reference" "(.*?)"', part).group(1)
        assert ref not in poses
        poses[ref] = (layer, x, y)
        if ref == "U1":
            assert "(start -48 -48)" in part and "(end 48 48)" in part
    assert (
        len(poses) == 469
        and len([n for n in poses if n.startswith("H")]) == 8
        and poses["U1"] == ("F.Cu", 104, 135)
    )
    out = {}
    for key, (w, h) in [("P06", (96, 96))] + [
        (key, spec["substrate"]) for key, spec in SPECS.items()
    ]:
        refs = sorted(
            ref
            for ref, (layer, x, y) in poses.items()
            if ref != "U1" and layer == "F.Cu" and abs(x - 104) < w / 2 and abs(y - 135) < h / 2
        )
        out[key] = dict(
            width=w,
            depth=h,
            side_margin_mm=(128 - w) / 2,
            front_origins_inside=len(refs),
            mount_origins=sum(r.startswith("H") for r in refs),
            references=refs,
        )
    return dict(
        pcb_sha256=hashlib.sha256(raw).hexdigest(),
        footprints=len(poses),
        board_mm=[128, 200],
        origin=[104, 135],
        projections=out,
    )


if __name__ == "__main__":
    result = inspect(sys.argv[1])
    path = HERE / "P06-projection.json"
    if "--check" in sys.argv:
        assert json.loads(path.read_bytes()) == result
    else:
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="ascii", newline="\n")
    for k, row in result["projections"].items():
        print(k, row["side_margin_mm"], row["front_origins_inside"])
