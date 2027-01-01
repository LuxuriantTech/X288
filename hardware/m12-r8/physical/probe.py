"""Trace all macro supply strips to labeled upper rails in the exported GDS."""
from collections import Counter
import argparse
import hashlib
import gzip
import json
from pathlib import Path
import klayout.db as k
from rails import require

P = Path(__file__).resolve().parent
STACK = (50, 66, 67, 125, 126, 133, 134)


def probe(gds, landing=P / "evidence/landing.json"):
    layout = k.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    require(layout.dbu == 0.001 and top is not None, "unit or top")
    library = json.loads(landing.read_bytes())
    # Extract by touching polygons. No use of DEF nets or PDNSim's graph here.
    netlist = k.LayoutToNetlist(top.name, layout.dbu)
    regions = {}
    counts = {}
    last = None
    for layer in STACK:
        shapes = k.Region(top.begin_shapes_rec(layout.layer(layer, 0)))
        regions[layer] = shapes
        counts[str(layer)] = shapes.size()
        require(counts[str(layer)] > 0, "missing layer")
        netlist.register(shapes, str(layer))
        netlist.connect(shapes)
        if last is not None:
            netlist.connect(last, shapes)
        last = shapes
    netlist.extract_netlist()

    def net(layer, point):
        result = netlist.probe_net(regions[layer], point)
        require(result is not None, f"no material on {layer} at {point}")
        return result.cluster_id

    rails = {}
    for layer in (126, 134):
        named = {}
        for shape in top.shapes(layout.layer(layer, 25)).each():
            label = shape.text
            require(label.string not in named, "duplicate rail name")
            named[label.string] = net(layer, k.Point(label.x, label.y))
        require(set(named) == {"VDD", "VSS"} and len(set(named.values())) == 2, "short or missing label")
        require(not rails or named == rails, "upper layers disagree")
        rails = named

    macros = []
    strips = Counter()
    for inst in top.each_inst():
        name = inst.cell.name
        if name not in library:
            continue
        model = library[name]
        physical = k.Region(inst.cell.begin_shapes_rec(layout.layer(50, 0)))
        expected = k.Region()
        per_pin = {}
        for pin, boxes in model["pins"].items():
            supply = "VSS" if pin == "VSS!" else "VDD"
            for coords in boxes:
                rect = k.Box(*coords)
                expected.insert(rect)
                point = inst.trans * rect.center()
                require(net(50, point) == rails[supply], f"{name} {pin} at {point} wrong grid")
            strips[pin] += len(boxes)
            per_pin[pin] = len(boxes)
        require((physical ^ expected).is_empty(), "merged master differs from pin view")
        macros.append([name, str(inst.trans), per_pin])
    require(len(macros) == 1 and sum(strips.values()) > 0, "incomplete probe")
    with (gzip.open if gds.suffix == ".gz" else open)(gds, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(top=top.name, sha256=digest, geometry=counts, pins=dict(strips),
                macros=sorted(macros), distinct_supply_components=len(set(rails.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gds", type=Path)
    parser.add_argument("record", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    evidence = probe(args.gds)
    blob = (json.dumps(evidence, sort_keys=True, indent=2) + "\n").encode()
    if args.write:
        args.record.write_bytes(blob)
    require(blob == args.record.read_bytes(), "GDS probe changed")
    print("GDS supply checks passed", evidence["pins"])
