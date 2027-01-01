"""Audit the M12 contact model against KiCad 10 XML and native PCB pad records.

Run with Python 3.11+ and the local layout.py. No CSV, links file, schematic
generator or project-directory convention is used as a source of evidence.
This verifies terminal assignments. Copper connectivity requires KiCad DRC.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

import layout


def require(condition, message):
    if not condition:
        raise ValueError(message)


def insert(table, key, value, source):
    require(key not in table, f"{source}: duplicate {key!r}")
    table[key] = value


def compare(expected, actual, source):
    if expected == actual:
        return
    issues = [f"{k!r} expected {expected.get(k)!r}, found {actual.get(k)!r}"
              for k in sorted(expected.keys() | actual.keys())
              if k not in actual or k not in expected or expected[k] != actual[k]]
    raise ValueError(f"{source}: {len(issues)} mismatch(es). " + " | ".join(issues[:6]))


def model():
    data = layout.build()
    parts, pins, pads = {}, {}, {}
    for part in data["components"]:
        ref = part["ref"]
        insert(parts, ref, (part["value"], part["footprint"]), "layout components")
        for pin, net in part["pins"].items():
            insert(pins, (ref, pin), net, "layout pins")
        for pin, net, *_ in part["pads"]:
            insert(pads, (ref, pin), net, "layout pads")
    require(parts and pins and all(pins.values()), "Missing layout components or nets")
    compare(pins, pads, "layout pad assignments")
    compare(data["net_counts"], dict(Counter(pins.values())), "layout net counts")
    return parts, pins


def unit_name(index):
    label = ""
    while index:
        index, letter = divmod(index-1, 26)
        label = chr(65+letter) + label
    return label


def check_units(comp, ref, expected):
    # The M12 sheet format assigns 96 contacts per full unit. Validate each
    # letter, its capacity and the complete disjoint partition of pin numbers.
    units = comp.findall("./units/unit")
    count = (len(expected)+95)//96
    require(len(units) == count, f"XML {ref}: expected {count} units, found {len(units)}")
    seen = {}
    for index, unit in enumerate(units):
        name = unit_name(index+1)
        require(unit.get("name") == name, f"XML {ref}: expected unit {name}")
        pins = unit.findall("./pins/pin")
        require(len(pins) == min(96, len(expected)-96*index), f"XML {ref}{name}: wrong pin count")
        for pin in pins:
            insert(seen, pin.attrib["num"], True, f"XML {ref} unit pins")
    compare(dict.fromkeys(expected, True), seen, f"XML {ref} unit pins")
    return count


def read_xml(path, parts, pins):
    root = ET.parse(path)
    libraries, refs, nodes, symbols, sheet_links = {}, {}, {}, {}, {}
    unit_counts = {}
    by_ref = {ref: [] for ref in parts}
    for ref, pin in pins:
        by_ref[ref].append(pin)
    for lib in root.findall("./libparts/libpart"):
        insert(libraries, (lib.attrib["lib"], lib.attrib["part"]), lib, "XML library")
    for comp in root.findall("./components/comp"):
        ref = comp.attrib["ref"]
        insert(refs, ref, (comp.findtext("value"), comp.findtext("footprint")), "XML components")
        require(ref in parts, f"XML unexpected reference {ref}")
        unit_counts[ref] = check_units(comp, ref, by_ref[ref])
        source = comp.find("libsource")
        require(source is not None, f"XML {ref}: missing library identity")
        lib = libraries[(source.attrib["lib"], source.attrib["part"])]
        for pin in lib.findall("./pins/pin"):
            num = pin.attrib["num"]
            require(pin.get("type") == "passive", f"XML {ref}.{num}: unexpected terminal type")
            insert(symbols, (ref, num), pin.attrib["name"], "XML library pins")
        sheet = comp.find("sheetpath")
        file = comp.find("./property[@name='Sheetfile']")
        require(sheet is not None and file is not None, f"XML {ref}: missing sheet metadata")
        # KiCad exports the first instance sheet and may list multiple symbol
        # UUIDs for that sheet in arbitrary order, including multi-sheet parts.
        paths = {sheet.attrib["tstamps"] + token for token in comp.findtext("tstamps", "").split()}
        require(paths, f"XML {ref}: missing symbol UUID")
        sheet_links[ref] = (sheet.attrib["names"], file.attrib["value"], paths)
    compare(parts, refs, "XML components")
    compare(pins, symbols, "XML symbol pin names")
    nets = {}
    for net in root.findall("./nets/net"):
        name = net.attrib["name"]
        terminals = net.findall("node")
        require(len(terminals) >= 2, f"XML net {name}: fewer than two contacts")
        insert(nets, name, len(terminals), "XML nets")
        for node in terminals:
            key = node.attrib["ref"], node.attrib["pin"]
            require(node.get("pintype") == "passive", f"XML {key}: unexpected terminal type")
            insert(nodes, key, name, "XML net nodes")
    compare(pins, nodes, "XML net nodes")
    compare(dict(Counter(pins.values())), nets, "XML net counts")
    return sheet_links, unit_counts


# Quoted text may include parentheses and escaped quotes. Retain the tree for
# one footprint at a time, skipping filled plane geometry and other objects.
TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def footprints(path):
    stack = []
    depth = 0
    root = False
    for match in TOKEN.finditer(path.read_text(encoding="utf-8-sig")):
        token = match.group()
        if token == "(":
            if depth == 0:
                require(not root, "Multiple PCB roots")
            depth += 1
            if stack:
                stack.append([])
        elif token == ")":
            require(depth > 0, "Unbalanced PCB close")
            if stack:
                group = stack.pop()
                if stack:
                    stack[-1].append(group)
                else:
                    yield group
            depth -= 1
        elif not root:
            require(depth == 1 and token == "kicad_pcb", "Missing KiCad PCB header")
            root = True
        elif stack:
            stack[-1].append(json.loads(token) if token.startswith('"') else token)
        elif depth == 2 and token == "footprint":
            stack.append(["footprint"])
        elif depth == 0:
            raise ValueError("Text outside PCB root")
    require(root and depth == 0, "Incomplete PCB document")


def fields(group, name):
    return [item for item in group if isinstance(item, list) and item and item[0] == name]


def scalar(group, name, where):
    items = fields(group, name)
    require(len(items) == 1 and len(items[0]) == 2, f"PCB {where}: missing or ambiguous {name}")
    return items[0][1]


def read_pcb(path, parts, pins, links):
    refs, nodes, functions = {}, {}, {}
    for fp in footprints(path):
        props = {}
        for prop in fields(fp, "property"):
            if prop[1] in ("Reference", "Value"):
                insert(props, prop[1], prop[2], "PCB footprint properties")
        ref = props["Reference"]
        insert(refs, ref, (props["Value"], fp[1]), "PCB footprints")
        require(ref in links, f"PCB unexpected reference {ref}")
        sheet, file, paths = links[ref]
        require(scalar(fp, "path", ref) in paths, f"PCB {ref}: incorrect schematic UUID path")
        require(scalar(fp, "sheetname", ref) == sheet and scalar(fp, "sheetfile", ref) == file,
                f"PCB {ref}: incorrect schematic sheet")
        for pad in fields(fp, "pad"):
            key = ref, pad[1]
            insert(nodes, key, scalar(pad, "net", key), "PCB pads")
            insert(functions, key, scalar(pad, "pinfunction", key), "PCB pin functions")
            require(scalar(pad, "pintype", key) == "passive", f"PCB {key}: unexpected terminal type")
    compare(parts, refs, "PCB footprints")
    compare(pins, nodes, "PCB pad nets")
    compare(pins, functions, "PCB pin functions")


def audit(xml, board):
    parts, pins = model()
    links, units = read_xml(xml, parts, pins)
    read_pcb(board, parts, pins, links)
    return dict(status="pass", components=len(parts), units=sum(units.values()),
                multi_unit_components=sum(n > 1 for n in units.values()),
                contacts=len(pins), nets=len(set(pins.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", required=True, type=Path, help="KiCad 10 kicadxml netlist")
    parser.add_argument("--board", required=True, type=Path, help="M12 native KiCad 10 board")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.xml, args.board), sort_keys=True))
    except (OSError, ValueError, KeyError, IndexError, ET.ParseError) as error:
        parser.exit(1, f"M12 parity failed: {error}\n")
