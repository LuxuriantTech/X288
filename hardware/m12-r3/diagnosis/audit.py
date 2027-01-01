"""Offline placement and connectivity measurements for OpenROAD GT2 DEF snapshots."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re
from sys import intern

HERE = Path(__file__).resolve().parent
R3 = HERE.parent / "physical"
R2 = next((HERE.parents[1] / n / "physical" for n in ("m12-r2", "X288-M12-R2")
           if (HERE.parents[1] / n / "physical").is_dir()), None)
DBU = 2000
WINDOW = (72670, 212824, 112718, 233712)
TILE = DBU * 5
PLACED = re.compile(r"\s*- (\S+) (\S+)(?: \+ SOURCE \w+)? \+ (?:PLACED|FIXED) "
                    r"\( (\d+) (\d+) \) (N|FS|FN|S) ;")
TERM = re.compile(r"\( (\S+) (\S+) \)")
BOX = re.compile(r"bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\) on Layer (\w+)")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse_def(path):
    """Read the OpenROAD writer's flat placement, port directions and signal endpoints."""
    cells, ports, nets, totals = {}, {}, {}, {}
    tables = {"COMPONENTS": cells, "PINS": ports, "NETS": nets}
    section = design = die = units = None
    finished = False
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="ascii") as f:
        for line in f:
            if section is None:
                if line.strip() == "END DESIGN":
                    finished = True
                elif line.startswith("DESIGN "):
                    design = line.split()[1]
                elif line.startswith("DIEAREA "):
                    die = tuple(map(int, re.findall(r"-?\d+", line)))
                elif line.startswith("UNITS "):
                    units = int(line.split()[3])
                elif line.startswith(("COMPONENTS ", "PINS ", "NETS ")):
                    section, n, _ = line.split()
                    totals[section] = int(n)
                continue
            if line.startswith("END "):
                require(line.strip() == "END " + section and
                        len(tables[section]) == totals[section], "invalid " + section)
                section = None
                continue
            if section == "COMPONENTS":
                m = PLACED.fullmatch(line.rstrip())
                require(m and m[1] not in cells, "bad component " + line[:90])
                cells[m[1]] = (intern(m[2]), int(m[3]), int(m[4]))
            elif section == "PINS" and line.startswith("    - "):
                name = line.split()[1]
                direction = line.split(" + DIRECTION ")[1].split()[0]
                require(name not in ports and direction in ("INPUT", "OUTPUT"), "bad port")
                ports[name] = direction
            elif section == "NETS" and line.startswith(("    - ", "      ( ")):
                if line.startswith("    - "):
                    net = line.split(None, 2)[1]
                    require(net not in nets, "duplicate net")
                    nets[net] = []
                terms = TERM.findall(line)
                require(terms, "no terminals " + net)
                nets[net].extend((a, intern(p)) for a, p in terms)
    require(units == DBU and design and die and len(die) == 4 and die[:2] == (0, 0),
            "unsupported design, units or die")
    require(finished and section is None and totals.keys() == tables.keys() and all(tables.values()),
            "incomplete DEF")
    return design, die, cells, ports, nets


def area(rect, window):
    x, y, u, v = rect
    l, b, r, t = window
    return max(0, min(u, r) - max(x, l)) * max(0, min(v, t) - max(y, b))


def inside(x, y, rect=WINDOW):
    l, b, r, t = rect
    return l <= x <= r and b <= y <= t


def um(rect):
    return [v / DBU for v in rect]


def placement(cells, dims, die, holds):
    rows, tiles = defaultdict(list), Counter()
    local = set()
    occupied = total = hold_area = 0
    for name, (cell, x, y) in cells.items():
        w, h = dims[cell]
        rect = x, y, x + w, y + h
        require(area(rect, die) == w * h and h in (288, 576) and y % 288 == 0, "bad extent " + name)
        for row in range(y, y+h, 288):
            rows[row].append((x, x + w, name))
        if inside(x, y):
            local.add(name)
        clipped = area(rect, WINDOW)
        occupied += clipped
        hold_area += clipped if name in holds else 0
        total += w * h
        for i in range(x // TILE, (x + w - 1) // TILE + 1):
            for j in range(y // TILE, (y + h - 1) // TILE + 1):
                box = i*TILE, j*TILE, (i+1)*TILE, (j+1)*TILE
                tiles[i, j] += area(rect, box)
    pairs = local_pairs = 0
    for row in rows.values():
        row.sort()
        for (_, end, a), (start, _, b) in zip(row, row[1:]):
            require(end <= start, "overlap " + a + "/" + b)
            if end == start and a in holds and b in holds:
                pairs += 1
                local_pairs += a in local and b in local
    full = sorted(((-value, i, j) for (i, j), value in tiles.items()
                   if (i+1)*TILE <= die[2] and (j+1)*TILE <= die[3]))
    percent = lambda value, box: round(100 * value / area(box, box), 4)

    window = None
    if area(WINDOW, die) == area(WINDOW, WINDOW):
        window = dict(origins=len(local), hold_origins=len(local & holds),
                      occupied_pct=percent(occupied, WINDOW), hold_area_pct=percent(hold_area, WINDOW),
                      abutting_hold_pairs=local_pairs)
    return local, dict(die_um=um(die), cells=len(cells), hold_cells=len(holds),
                       die_occupied_pct=percent(total, die), abutting_hold_pairs=pairs,
                       reference_window=window,
                       densest_full_5um_tiles=[dict(lower_left_um=um((i*TILE, j*TILE)),
                                                   occupied_pct=round(-100*v/TILE**2, 4))
                                               for v, i, j in full[:5]])


def topology(cells, ports, nets, holds, local):
    buffers = {n for n, (c, x, y) in cells.items() if "_buf_" in c}
    require(holds <= buffers, "hold name on non-buffer")
    incoming, driving, adjacent = {}, {}, defaultdict(list)
    seen_drivers = set()
    connected_ports = set()
    for net, terms in nets.items():
        drivers = []
        for n, pin in terms:
            if n == "PIN":
                require(pin in ports and pin not in connected_ports, "bad external terminal")
                connected_ports.add(pin)
                if ports[pin] == "INPUT":
                    drivers.append((n, pin))
            else:
                require(n in cells, "unknown instance " + n)
                if pin in ("Q", "Y"):
                    drivers.append((n, pin))
        require(len(drivers) == 1, "expected one driver " + net)
        src = drivers[0]
        require(src not in seen_drivers, "driver on multiple nets " + "/".join(src))
        seen_drivers.add(src)
        driving[net] = src
        if src[0] in buffers:
            incoming.setdefault(src[0], {})["out"] = net
        for n, pin in terms:
            if (n, pin) == src or n == "PIN":
                continue
            if n in buffers:
                record = incoming.setdefault(n, {})
                require(pin == "A" and "in" not in record, "bad buffer A " + n)
                record["in"] = src
            if "_dff" not in cells[n][0]:
                adjacent[src].append((n, "Y"))
    require(connected_ports == ports.keys(), "missing external terminal")
    data = {("PIN", pin) for pin in ports if re.fullmatch(r"rsp_rdata\[\d+\]", pin)
            and ports[pin] == "INPUT"}
    reachable = set(data)
    queue = list(data)
    for vertex in queue:
        for sink in adjacent.get(vertex, ()):
            if sink not in reachable:
                reachable.add(sink)
                queue.append(sink)
    del adjacent, seen_drivers
    cache = {}

    def trace(n):
        chain = []
        while n in buffers and n not in cache:
            require(n not in chain, "buffer loop " + n)
            chain.append(n)
            require(n in incoming and "in" in incoming[n], "missing buffer input " + n)
            n, pin = incoming[n]["in"]
        root, depth = cache[n] if n in cache else ((n, pin), 0)
        for instance in reversed(chain):
            depth += instance in holds
            cache[instance] = root, depth
        return root, depth

    for name in buffers:
        trace(name)

    # Compare named gate-level wiring across runs that moved or inserted buffers.
    # Encode the source for every non-buffer sink, including primary outputs.
    links = {}
    for net, terms in nets.items():
        src = driving[net]
        root = cache[src[0]][0] if src[0] in buffers else src
        for sink in terms:
            if sink != src and sink[0] not in buffers:
                require(sink not in links, "duplicate load " + "/".join(sink))
                links[sink] = root
    digest = hashlib.sha256()
    for n in sorted(cells.keys() - buffers):
        digest.update(f"cell {n} {cells[n][0]}\n".encode("ascii"))
    for n in sorted(ports):
        digest.update(f"port {n} {ports[n]}\n".encode("ascii"))
    for sink in sorted(links):
        digest.update(("link " + " ".join(sink + links[sink]) + "\n").encode("ascii"))

    fanout, roots, depths = {}, {}, {}
    for n in holds:
        require("out" in incoming[n], "missing hold output " + n)
        fanout[n] = len(nets[incoming[n]["out"]]) - 1
        (i, p), depths[n] = cache[n]
        roots[n] = "port/" + p.split("[")[0] if i == "PIN" else "cell/" + cells[i][0].split("_")[2]

    def stats(subset):
        return dict(hold_cells=len(subset), response_reachable=sum((n, "Y") in reachable for n in subset),
                    upstream_sources=Counter(roots[n] for n in subset),
                    output_fanout=Counter(str(fanout[n]) for n in subset),
                    depth=Counter(str(depths[n]) for n in subset),
                    max_depth=max((depths[n] for n in subset), default=0))

    summary = dict(nets=len(nets), response_inputs=len(data), all_holds=stats(holds),
                   collapsed_links=len(links), collapsed_sha256=digest.hexdigest(),
                   window_holds=stats(holds & local))
    return driving, reachable, summary

def markers(path, cells, nets, driving, reachable, holds):
    lines = path.read_text(encoding="ascii").splitlines()
    require(len(lines) % 3 == 0, "truncated marker")
    layers, kinds, flags, counts, tiles = (Counter() for _ in range(5))
    bounds = None
    for line, sources, bbox in zip(lines[::3], lines[1::3], lines[2::3]):
        m = BOX.fullmatch(bbox.strip())
        require(line.startswith("violation type: ") and sources.strip().startswith("srcs: ") and m,
                "unexpected DRC record")
        layers[m[5]] += 1
        kinds[line.split(": ", 1)[1]] += 1
        x, y, u, v = [Decimal(a) * DBU for a in m.groups()[:4]]
        require(x <= u and y <= v, "inverted marker")
        if bounds is None:
            bounds = x, y, u, v
        bounds = min(x, bounds[0]), min(y, bounds[1]), max(u, bounds[2]), max(v, bounds[3])
        tile = int((x+u) // (2*TILE)), int((y+v) // (2*TILE))
        tiles[tile] += 1
        tags = set()
        for source in set(sources.split()[1:]):
            kind, value = source.split(":", 1)
            if kind == "inst":
                require(value in cells, "unknown marker instance " + value)
                if value in holds:
                    tags.add("hold_instance_or_net")
                if (value, "Y") in reachable:
                    tags.add("response_reachable")
                continue
            require(kind == "net" and value in nets, "unknown marker source " + source)
            counts[value] += 1
            terms = nets[value]
            if driving[value] in reachable:
                tags.add("response_reachable")
            if any(n in holds for n, p in terms):
                tags.add("hold_instance_or_net")
            if driving[value][0] in holds:
                tags.add("hold_driven")
            if len(terms) == 2 and all(n in holds for n, p in terms):
                tags.add("hold_to_hold_single_load")
            for limit in (5, 20, 50):
                if len(terms) > limit:
                    tags.add("fanout_at_least_" + str(limit))
        flags.update(tags)
    return dict(total=len(lines)//3, by_layer=layers, by_type=kinds, source_flags=flags,
                bounds_um=[float(v / DBU) for v in bounds] if bounds else None,
                most_marked_nets=[dict(net=k, markers=-v, driver="/".join(driving[k]),
                                       fanout=len(nets[k])-1)
                                  for v, k in sorted((-v, k) for k, v in counts.items())[:10]],
                most_marked_5um_tiles=[dict(lower_left_um=um((i*TILE, j*TILE)), markers=-v)
                                       for v, (i, j) in sorted((-v, k) for k, v in tiles.items())[:5]])


def timing(folder):
    result = {}
    paths = (folder / "extracted.rpt").read_text(encoding="ascii").split("Startpoint: ")[1:]
    for label, file in (("estimated", "classes.txt"), ("extracted", "extraction.txt")):
        report = (folder / file).read_text(encoding="ascii")
        stage = {}
        for direction in ("min", "max"):
            slack = re.findall(r"^worst slack " + direction + r" ([-\d.]+)$", report, re.M)
            failures = re.findall(r"^FAILING " + direction + r" (\d+)$", report, re.M)
            require(len(slack) == len(failures) == 1, "bad timing summary " + file)
            entry = dict(slack_ps=float(slack[0]), failing_endpoints=int(failures[0]))
            if label == "extracted":
                part, = [p for p in paths if "Path Type: " + direction + "\n" in p]
                value, = re.findall(r"([-.\d]+) +slack \(", part)
                require(float(value) == entry["slack_ps"], "path and summary disagree")
                entry.update(start=part.split()[0], end=part.split("Endpoint: ")[1].split()[0],
                             hold_buffers=len(set(re.findall(r"\b(hold\d+)/", part))),
                             clock_delays_ps=[float(v) for v in re.findall(
                                 r"^\s*([-\d.]+)\s+[-\d.]+\s+clock network delay", part, re.M)])
            stage[direction] = entry
        result[label] = stage
    return result


def inspect(path, drc, sizes):
    design, die, cells, ports, nets = parse_def(path)
    holds = {n for n in cells if n.startswith("hold")}
    local, place = placement(cells, json.loads(sizes.read_text(encoding="ascii")), die, holds)
    driving, reachable, graph = topology(cells, ports, nets, holds, local)
    if place["reference_window"] is None:
        graph["window_holds"] = None
    dr = None if drc is None else markers(drc, cells, nets, driving, reachable, holds)
    return dict(design=design, reference_window_um=um(WINDOW),
                placement=place, topology=graph, markers=dr)


def reference():
    require(R2 is not None, "expected sibling m12-r2/physical or X288-M12-R2/physical")
    results = {}
    for branch in ("chiplet", "corrected"):
        folder = R2 / branch
        row = inspect(folder / "routed.def.gz", folder / "route.drc", R2 / "cells.json")
        row["timing"] = timing(folder)
        require(row["design"] == "m12_chiplet" and row["topology"]["response_inputs"] == 192,
                "not the expected R2 design")
        results[branch] = row
    require(results["corrected"]["markers"]["bounds_um"] == um(WINDOW), "reference window changed")
    require(results["chiplet"]["topology"]["collapsed_sha256"] ==
            results["corrected"]["topology"]["collapsed_sha256"], "R2 connectivity changed")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", type=Path, help="analyze one plain or gzipped DEF")
    parser.add_argument("--drc", type=Path, help="optional OpenROAD marker file for --inspect")
    parser.add_argument("--sizes", type=Path, default=R3 / "cells.json", help="GT2 cell dimensions in DBU")
    parser.add_argument("--output", type=Path, help="write inspection JSON here")
    parser.add_argument("--write", action="store_true", help="regenerate results.json from R2")
    args = parser.parse_args()
    if args.inspect:
        require(not args.write, "use --output with --inspect")
        doc = inspect(args.inspect, args.drc, args.sizes)
        target = args.output
    else:
        require(not args.output and not args.drc, "use --inspect for a candidate")
        doc = reference()
        target = HERE / "results.json"
    text = json.dumps(doc, indent=2, sort_keys=True) + "\n"
    if not args.inspect and not args.write:
        require(target.read_text(encoding="ascii") == text, "R2 results differ")
        print("PASS R2 diagnosis: placement, connectivity, final markers and timing reports")
    elif target:
        with target.open("w", encoding="ascii", newline="\n") as f:
            f.write(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
