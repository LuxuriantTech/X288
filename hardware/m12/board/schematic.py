"""Build the X288 M12 sheet hierarchy and local symbols from a contact map.

Usage: python -B schematic.py input.json output_dir
The output directory must also contain the board's footprint library, fp-lib-table
and M12.kicad_pro for an integrated KiCad check. This script never edits them.
"""
import argparse
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
import re
from uuid import NAMESPACE_URL, uuid5


def key(name):
    return str(uuid5(NAMESPACE_URL, "https://ardoise.invalid/x288/m12/" + name))


ROOT = key("root")
STEP = 3.81
STROKE = "(stroke (width 0.254) (type default))"


def order(name):
    return tuple(int(k) if k.isdigit() else k for k in re.split(r"(\d+)", name))


def q(value):
    return json.dumps(str(value), ensure_ascii=False)


def uid(name):
    return f'(uuid "{key(name)}")'


def pos(x, y):
    return f"{round(x, 4):g} {round(y, 4):g}"


def effects(size=1.27, justify="", hidden=False):
    return (f"(effects (font (size {size} {size}))"
            + (f" (justify {justify})" if justify else "")
            + (" (hide yes)" if hidden else "") + ")")


def prop(label, value, x, y, hidden=False, size=1.27):
    return f"(property {q(label)} {q(value)} (at {pos(x, y)} 0) {effects(size, hidden=hidden)})"


def text(value, x, y, size, name, justify="left"):
    return (f"(text {q(value)} (exclude_from_sim no) (at {pos(x, y)} 0) "
            f"{effects(size, justify)} {uid(name)})")


def line(x, y, end, name):
    return (f"(polyline (pts (xy {pos(x, y)}) (xy {pos(end, y)})) "
            f"{STROKE} (fill (type none)) {uid(name)})")


def symbol_id(u):
    return key(f"symbol/{u['ref']}/{u['number']}")


def sheet_id(u):
    return key("sheet/" + u["stem"])


def links(units):
    result = {}
    for ref, group in units.items():
        first = group[0]
        stem = first["stem"]
        paths = [f"/{sheet_id(u)}/{symbol_id(u)}" for u in group]
        result[ref] = dict(path=paths[0], sheetname=f"/{stem}/", sheetfile=stem+".kicad_sch",
                           sheet_uuid=sheet_id(first), symbol_uuid=symbol_id(first),
                           root_uuid=ROOT, lib_id="M12:Terminal_"+ref, unit_paths=paths)
    return result


def make_units(part):
    ref = part["ref"]
    pins = sorted(part["pins"].items(), key=lambda p: order(p[0]))
    if not pins or any(not p or not net for p, net in pins):
        raise ValueError(f"{ref} has missing contacts or empty net names")
    if len(pins) > 2:
        # Keep individual signals in pin order and place shared rails together.
        counts = Counter(net for _, net in pins)
        pins.sort(key=lambda p: (counts[p[1]] > 1, p[1] == "GND",
                                 order(p[1]) if counts[p[1]] > 1 else ()))
    form = ref[0] if len(pins) == 2 and re.fullmatch(r"[CR]\d+", ref) else "box"
    units = []
    # A full unit has 48 rows on each side. All anchors lie on the 50 mil grid.
    for i in range(0, len(pins), 96):
        chunk = pins[i:i+96]
        rows = (len(chunk)+1)//2
        max_net = max(len(net) for _, net in chunk)
        half = 2.54 if form != "box" else max(16.51, 2.54 + 1.27*max_net)
        lead = 3.81 if form != "box" else max(7.62, 1.27*(1+max(len(pin) for pin, _ in chunk)))
        units.append(dict(ref=ref, part=part, pins=chunk, form=form, number=len(units)+1,
                          rows=rows, height=STEP*(rows-1), half=half, lead=lead,
                          span=max(half+lead+13+max_net*1.52, len(part["value"])*.8+3)))
    return units


def plan(design):
    groups = defaultdict(list)
    units = {}
    nets = Counter()
    for part in sorted(design["components"], key=lambda c: (c["ref"] != "U1", order(c["ref"]))):
        ref = part["ref"]
        if ref in units or not re.fullmatch(r"[A-Za-z]+\d+", ref):
            raise ValueError(f"Duplicate or invalid reference {ref!r}")
        units[ref] = make_units(part)
        nets.update(part["pins"].values())
        group = str(part.get("group") or "Other")
        groups[group].extend(units[ref])
    if not units or min(nets.values()) < 2:
        raise ValueError(f"Missing components or unpaired nets: {[n for n in nets if nets[n] < 2]}")
    pages = []
    stems = set()
    for group, items in groups.items():
        stem = re.sub("[^a-z0-9]+", "_", group.lower()).strip("_") or "contacts"
        while stem in stems:
            stem += "_group"
        stems.add(stem)
        span = max(u["span"] for u in items)
        cols = min(5, int(381/(span*2)))
        if not cols:
            raise ValueError(f"Contact labels in group {group!r} exceed A3 sheet width")
        # Centering an even column count uses half a pitch. Keep that half
        # on the 1.27 mm connection grid, including four-column banks.
        pitch = 2.54*int(150/cols)
        col = cols
        seq = 0
        for u in items:
            if col < cols and y + u["height"] > 236.22:
                col += 1
                y = 50.8
            if col == cols:
                seq += 1
                page = dict(stem=f"{stem}_{seq:02d}", title=group.replace("_", " "),
                            number=len(pages)+2, seq=seq, units=[])
                pages.append(page)
                col = 0
                y = 50.8
            u.update(x=209.55 + (col-(cols-1)/2)*pitch, y=y, stem=page["stem"])
            page["units"].append(u)
            y += u["height"] + 17.78
    return pages, units


def slots(u):
    for i, (pin, net) in enumerate(u["pins"]):
        side = -1 if i < u["rows"] else 1
        yield pin, net, side, side*(u["half"]+u["lead"]), STEP*(i % u["rows"])


def library(group, embedded):
    ref = group[0]["ref"]
    name = "Terminal_" + ref
    lib = ("M12:" if embedded else "") + name
    prefix = re.sub(r"\d+$", "", ref)
    style = ("(pin_names (offset 1.27))" if group[0]["form"] == "box"
             else "(pin_numbers (hide yes)) (pin_names (offset 0.5) (hide yes))")
    out = [f"(symbol {q(lib)} {style} (exclude_from_sim no) (in_bom yes) (on_board yes)",
           prop("Reference", prefix, 0, 5.08), prop("Value", name, 0, -5.08),
           prop("Footprint", "", 0, 0, True), prop("Datasheet", "", 0, 0, True)]
    for u in group:
        out.append(f'(symbol "{name}_{u["number"]}_1"')
        if u["form"] == "C":
            for dx in (-.635, .635):
                out.append(f"(polyline (pts (xy {dx} -2.54) (xy {dx} 2.54)) {STROKE} (fill (type none)))")
        else:
            h, w = (1.27 if u["form"] == "R" else 2.54), u["half"]
            out.append(f'(rectangle (start {pos(-w,h)}) (end {pos(w,-h-u["height"])}) '
                       f'{STROKE} (fill (type background)))')
        length = 5.715 if u["form"] == "C" else round(u["lead"], 4)
        for pin, net, side, dx, dy in slots(u):
            out.append(f"(pin passive line (at {pos(dx,-dy)} {0 if side < 0 else 180}) "
                       f"(length {length}) (name {q(net)} {effects(1.143)}) "
                       f"(number {q(pin)} {effects(1.016)}))")
        out.append(")")
    return "\n".join(out + [")"])


def wire(x, y, x2, y2, name):
    return (f"(wire (pts (xy {pos(x,y)}) (xy {pos(x2,y2)})) "
            f"(stroke (width 0) (type default)) {uid(name)})")


def banks(u):
    for (side, net), run in groupby(slots(u), key=lambda s: (s[2], s[1])):
        yield side, net, list(run)


def connect(u, bank_counts):
    """Tie repeated rails to a bus of explicit wires. Every net has two or more labels."""
    x, y = u["x"], u["y"]
    for side, net, run in banks(u):
        # If this is the net's only bank, label its two halves individually.
        sections = [run[:1], run[1:]] if bank_counts[net] == 1 else [run]
        for bank in sections:
            # A tap at the first contact makes a three-way junction even on
            # long rails. A middle tap would produce a four-way crossing.
            end = x + bank[0][3] + side*3.81
            angle = 0 if side > 0 else 180
            anchor = y + bank[0][4]
            for i, (pin, _, _, dx, dy) in enumerate(bank):
                tag = u["ref"] + "/" + pin
                yield wire(x+dx, y+dy, end, y+dy, "wire/"+tag)
                if i:
                    yield wire(end, y+bank[i-1][4], end, y+dy, "rail/"+tag)
                if i < len(bank)-1:
                    yield (f"(junction (at {pos(end,y+dy)}) (diameter 0) "
                           f'(color 0 0 0 0) {uid("junction/"+tag)})')
            target = end
            label_tag = u["ref"] + "/" + bank[0][0]
            if len(bank) > 1:
                target += side*2.54
                yield wire(end, anchor, target, anchor, "tap/"+label_tag)
            style = effects(1.143, "left" if side > 0 else "right")
            yield (f"(global_label {q(net)} (shape bidirectional) (at {pos(target,anchor)} {angle}) "
                   f'{style} {uid("label/"+label_tag)})')


def instance(u):
    x, y, ref = u["x"], u["y"], u["ref"]
    n, part = u["number"], u["part"]
    yield (f'(symbol (lib_id "M12:Terminal_{ref}") (at {pos(x,y)} 0) (unit {n}) '
           f'(exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{symbol_id(u)}")')
    yield prop("Reference", ref, x, y-5.08, size=1.524)
    yield prop("Value", part["value"], x, y+u["height"]+5.08)
    yield prop("Footprint", part["footprint"], x, y, True)
    yield prop("Datasheet", "", x, y, True)
    for pin, _ in u["pins"]:
        yield f'(pin {q(pin)} {uid("pin/"+ref+"/"+pin)})'
    yield f'(instances (project "M12" (path "/{ROOT}/{sheet_id(u)}" (reference "{ref}") (unit {n})))))'


def shell(title, stem="", paper="A3"):
    identifier = uid("file/"+stem if stem else "root")
    return [f'(kicad_sch (version 20250114) (generator "ardoise") {identifier} (paper "{paper}")',
            f'(title_block (title {q("X288 M12   /   "+title)}) (company "Ardoise") '
            '(comment 1 "Design study only. Do not fabricate."))']


def child(page, defs, bank_counts):
    stem, items = page["stem"], page["units"]
    title = f'{page["title"]}    /    {page["seq"]:02d}'
    contacts = sum(len(u["pins"]) for u in items)
    distinct = len({net for u in items for _, net in u["pins"]})
    net_count = f"{distinct} net" + ("s" if distinct != 1 else "")
    out = shell(title, stem) + ["(lib_symbols"]
    out.extend(defs[ref] for ref in dict.fromkeys(u["ref"] for u in items))
    out += [")", text("ARDOISE    /    X288 M12    /    ELECTRICAL DESIGN", 18, 18, 1.65, stem+"/brand"),
            text(title, 18, 28, 3.2, stem+"/title"),
            text(f'{contacts} contacts    /    {net_count}    /    Sheet {page["number"]:02d}',
                 401, 28, 1.8, stem+"/count", "right"),
            line(18, 36, 401, stem+"/line")]
    for u in items:
        out.extend(instance(u))
        out.extend(connect(u, bank_counts))
    out.append(text("Matching labels connect across sheets. Pin names identify nets. All terminals are passive.",
                    18, 270, 1.6, stem+"/note"))
    return "\n".join(out + ["(embedded_fonts no))", ""])


def index(pages, units):
    count = len(pages)
    for paper, width, height in (("A3", 420, 297), ("A2", 594, 420), ("A1", 841, 594), ("A0", 1189, 841)):
        rows = (height-105)//24
        cols = max(2, (count+rows-1)//rows)
        pitch = (width-38)/cols
        if pitch >= 90:
            break
    else:
        raise ValueError("Too many child sheets for the M12 index")
    contacts = sum(len(u["pins"]) for group in units.values() for u in group)
    out = shell("Sheet index", paper=paper) + [
        "(lib_symbols)",
        text("ARDOISE    /    X288 M12    /    ELECTRICAL DESIGN", 18, 18, 1.65, "brand"),
        text("X288 M12 board", 18, 31, 4.2, "title"),
        text(f"{len(units)} components    /    {contacts} contacts    /    {count+1} sheets",
             width-19, 31, 2.1, "totals", "right"),
        text("Open a sheet to inspect its contacts. Letters following a reference identify units of one component.",
             18, 43, 1.9, "legend"),
        line(18, 51, width-19, "divider")]
    for i, page in enumerate(pages):
        x, y = 19.05 + pitch*(i % cols), 62.23 + (i//cols)*24
        stem = page["stem"]
        items = page["units"]
        refs = list(dict.fromkeys(u["ref"] for u in items))
        description = refs[0] if len(refs) == 1 else refs[0] + " to " + refs[-1]
        if len(refs) == 1 and len(units[refs[0]]) > 1:
            description += f'   /   Unit {items[0]["number"]}'
            if len(items) > 1:
                description += f' to {items[-1]["number"]}'
            nets = list(dict.fromkeys(net for u in items for _, net in u["pins"]))
            summary = ", ".join(nets)
            description += "   /   " + (summary if len(summary) <= 19 else f"{len(nets)} nets")
        description += f'   /   {sum(len(u["pins"]) for u in items)} contacts'
        title = f'{i+2:02d}    {page["title"]}    /    {page["seq"]:02d}'
        out.extend([f'(sheet (at {pos(x,y)}) (size {pos(pitch-7,14)}) (exclude_from_sim no) '
                    '(in_bom yes) (on_board yes) (dnp no)',
                    f'(stroke (width 0.3) (type solid)) (fill (color 0 0 0 0)) {uid("sheet/"+stem)}',
                    prop("Sheetname", stem, x+2.54, y+9.3, True),
                    prop("Sheetfile", stem+".kicad_sch", x+2.54, y+11.7, True),
                    f'(instances (project "M12" (path "/{ROOT}" (page "{i+2}")))))',
                    text(title, x+2.54, y+4.4, round(min(1.75, (pitch-14)/len(title)), 3), "title/"+stem),
                    text(description, x+2.54, y+9.3, round(min(1.36, (pitch-14)/len(description)), 3),
                         "detail/"+stem)])
    out.extend([text("The terminal model checks connectivity only. Electrical behavior requires separate validation.",
                     18, height-33, 1.6, "scope"),
                text("Design study only. Do not use for fabrication or assembly.", 18, height-25, 1.6, "warning")])
    return "\n".join(out + ['(sheet_instances (path "/" (page "1"))) (embedded_fonts no))', ""])


def generate(design, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)

    def write(name, data):
        (destination/name).write_bytes(data.encode("utf-8"))

    pages, units = plan(design)
    defs = {ref: library(group, True) for ref, group in units.items()}
    bank_counts = Counter(net for group in units.values() for u in group for _, net, _ in banks(u))
    for page in pages:
        write(page["stem"]+".kicad_sch", child(page, defs, bank_counts))
    write("M12.kicad_sch", index(pages, units))
    write("M12.kicad_sym", "\n".join(['(kicad_symbol_lib (version 20241209) (generator "ardoise")',
                                      *(library(group, False) for group in units.values()), ")", ""]))
    write("sym-lib-table", '(sym_lib_table (version 7) (lib (name "M12") (type "KiCad") '
          '(uri "${KIPRJMOD}/M12.kicad_sym") (options "") (descr "X288 M12 terminal symbols")))\n')
    mapping = links(units)
    write("links.json", json.dumps(mapping, indent=2, ensure_ascii=False)+"\n")
    return mapping


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    result = generate(json.loads(args.input.read_bytes()), args.output_dir)
    print(f"M12 schematic generated with {len(result)} component links.")
