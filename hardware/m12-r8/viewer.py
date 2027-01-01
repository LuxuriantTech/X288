"""Produce a local bank explorer and flat measurements from captured transactions."""
import csv
import gzip
import io
import json
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT/name).read_bytes())


def captures(group):
    raw = gzip.decompress((ROOT/f"sim/{group}.txt.gz").read_bytes()).decode("ascii")
    frames = []
    for line in raw.splitlines():
        if line.startswith("BEGIN"):
            frames.append({})
        if line.startswith("BUS"):
            v = line.split()
            frames[-1][int(v[1])] = [*map(int, v[2:6]), *(int(i, 16) for i in v[6:])]
    return frames


def exports():
    metrics = read("sim/results.json")
    data = []
    for group, indexes in (("eight", [1, 0, 6]), ("one", [1, 0])):
        raw = captures(group)
        for i in indexes:
            m = metrics[group][i]
            data.append(dict(m, bus=raw[i]))
    html = (ROOT/"viewer.html.in").read_text(encoding="utf-8")
    svg = (ROOT/"synthesis/results/floorplan.svg").read_text(encoding="utf-8")
    # Keep the actual macro positions. The detailed density map is in the standalone SVG.
    svg = re.sub(r"<path [^>]*/>", "", svg)
    svg = svg.replace("243,904 shell cells, shaded by count per 20 µm bin", "Shell cells omitted from this view")
    svg = svg.replace("Darker bins contain more cell centres. ", "")
    html = html.replace("@@DATA@@", json.dumps(data, separators=(",", ":"))).replace("@@MAP@@", svg)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    labels = "seed fixture profile math_units cycles input_words output_words dot2_beats output_stalls fault".split()
    ports = list(data[0]["ports"])
    phases = list(data[0]["phase_clocks"])
    writer.writerow([*labels, *ports, *["cycles_"+k for k in phases], "output_sha256"])
    for row in metrics["eight"]+metrics["one"]:
        writer.writerow([*(row[k] for k in labels), *(row["ports"][k] for k in ports),
                         *(row["phase_clocks"].get(k, "") for k in phases), row["output_sha256"]])
    return {"Explore-M12-R8.html": html.encode(), "X288-M12-R8-cycles.csv": out.getvalue().encode()}


if __name__ == "__main__":
    for name, result in exports().items():
        if "--check" in sys.argv:
            if (ROOT/name).read_bytes() != result:
                raise ValueError(f"{name} differs from current evidence")
        else:
            (ROOT/name).write_bytes(result)
        print(name, len(result), "bytes")
