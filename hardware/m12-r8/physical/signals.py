"""Verify every SRAM signal endpoint against the routed structural Verilog."""
import re
from collections import Counter
from rails import require


def normalized(net):
    # DEF quotes literal brackets in hierarchical names. Verilog uses an
    # escaped identifier followed by a space before a bus index.
    return "".join(net.split()).replace("\\", "")


def endpoints(verilog, design):
    expected = {}
    ports = {}
    instances = re.findall(r"RM_IHPSG13_1P_512x(32)_c2_bm_bist (u_sram)\s*\((.*?)\);", verilog, re.S)
    require(len(instances) == 1, "macro instances")
    for size, name, pins in instances:
        name = normalized(name)
        width = int(size)
        require(name not in ports and name == "u_sram", "master")
        active = "A_CLK A_REN A_WEN A_MEN A_DLY A_BIST_EN A_BIST_CLK A_BIST_REN A_BIST_WEN A_BIST_MEN"
        shape = dict.fromkeys(active.split(), 1)
        shape.update(A_ADDR=9, A_BIST_ADDR=9)
        shape.update(dict.fromkeys("A_DOUT A_DIN A_BM A_BIST_DIN A_BIST_BM".split(), width))
        ports[name] = width
        for port, group in re.findall(r"\.(A_\w+)\(([^)]+)\)", pins):
            values = list(reversed(group.strip("{} \n").split(",")))
            require(len(values) == shape.pop(port, None), "port width")
            for index, bit in enumerate(values):
                key = (name, port if len(values) == 1 else f"{port}[{index}]")
                expected[key] = normalized(bit)
        require(not shape, "missing signal")
    require(len(expected) == 188, "signal count")
    tied = {normalized(net): int(value == "HI") for value, net in
            re.findall(r"sg13g2_tie(?:hi|lo)\s+\S+\s+\(\.L_(HI|LO)\(([^)]+)\)\);", verilog)}
    count = Counter()
    for (_, pin), net in expected.items():
        level = 0 if pin.startswith("A_BIST_") else 1 if pin.startswith(("A_DLY", "A_BM[")) else None
        if level is not None:
            require(tied.get(net) == level, "wrong SRAM tie level")
            count[level] += 1
    require(count == {0: 78, 1: 33}, "strap count")

    got = {}
    routes = set()
    for entry in design.split("\nNETS ", 1)[1].split("END NETS", 1)[0].split("\n    - "):
        if "( u_sram " not in entry:
            continue
        net = normalized(entry.split(None, 1)[0])
        require(" + ROUTED " in entry, "missing physical wire")
        for inst, pin in re.findall(r"\( (u_sram) (A_\S+) \)", entry):
            key = (normalized(inst), pin)
            require(key not in got, "duplicate endpoint")
            got[key] = net
            routes.add(net)
    require(expected == got, "signal disagreement between Verilog and DEF")
    return dict(instances=len(ports), signal_bits=len(got), connected_nets=len(routes),
                tied_high=count[1], tied_low=count[0], functional=len(got)-sum(count.values()))


def logic(verilog, design):
    """Match placed standard-cell names, masters and scalar terminals, plus top pins."""
    cells = {}
    expected = {}
    for kind, name, pins in re.findall(r"^ (sg13g2_\w+) (\S+)\s*\((.*?)\);", verilog, re.M | re.S):
        require(name not in cells, "duplicate cell")
        cells[name] = kind
        for pin, net in re.findall(r"\.(\w+)\(([^)]+)\)", pins):
            require((name, pin) not in expected, "duplicate cell terminal")
            expected[name, pin] = normalized(net)
    for count, name in re.findall(r"^ (?:input|output) (?:\[(\d+):0\] )?(\w+);", verilog, re.M):
        for port in ([name] if not count else [f"{name}[{n}]" for n in range(int(count)+1)]):
            expected["PIN", port] = port
    placed = re.findall(r"^    - (\S+) (sg13g2_\w+) .*?\+ PLACED ", design, re.M)
    require(len(placed) == len(cells) == 501 and dict(placed) == cells, "placed cell names and masters")
    got = {}
    entries = design.split("\nNETS ", 1)[1].split("END NETS", 1)[0].split("\n    - ")[1:]
    require(len(entries) == 664, "signal net count")
    for entry in entries:
        net = normalized(entry.split(None, 1)[0])
        require(" + ROUTED " in entry, "missing route")
        for name, pin in re.findall(r"\( (\S+) (\S+) \)", entry.split(" + USE ")[0]):
            if name == "u_sram":
                continue
            require((name, pin) not in got, "duplicate DEF terminal")
            got[name, pin] = net
    require(got == expected, "logic or top terminal mismatch")
    ports = sum(name == "PIN" for name, pin in got)
    return dict(cells=len(cells), terminals=len(got)-ports, ports=ports, nets=len(entries))
