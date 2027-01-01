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
    instances = re.findall(r"RM_IHPSG13_1P_512x(32|8)_\w+ (\\\S+)\s*\((.*?)\);", verilog, re.S)
    require(len(instances) == 16, "macro instances")
    for size, name, pins in instances:
        name = normalized(name)
        width = int(size)
        require(name not in ports and name.endswith(".u_data" if width == 32 else ".u_parity"), "master")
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
    require(len(expected) == 2048, "signal count")
    tied = {normalized(net): int(value == "HI") for value, net in
            re.findall(r"sg13g2_tie(?:hi|lo)\s+\S+\s+\(\.L_(HI|LO)\(([^)]+)\)\);", verilog)}
    count = Counter()
    for (_, pin), net in expected.items():
        level = 0 if pin.startswith("A_BIST_") else 1 if pin.startswith(("A_DLY", "A_BM[")) else None
        if level is not None:
            require(tied.get(net) == level, "wrong SRAM tie level")
            count[level] += 1
    require(count == {0: 864, 1: 336}, "strap count")

    got = {}
    routes = set()
    for entry in design.split("\nNETS ", 1)[1].split("END NETS", 1)[0].split("\n    - "):
        if ".u_parity " not in entry and ".u_data " not in entry:
            continue
        net = normalized(entry.split(None, 1)[0])
        require(" + ROUTED " in entry, "missing physical wire")
        for inst, pin in re.findall(r"\( (\S+\.u_(?:data|parity)) (A_\S+) \)", entry):
            key = (normalized(inst), pin)
            require(key not in got, "duplicate endpoint")
            got[key] = net
            routes.add(net)
    require(expected == got, "signal disagreement between Verilog and DEF")
    return dict(instances=len(ports), signal_bits=len(got), connected_nets=len(routes),
                tied_high=count[1], tied_low=count[0], functional=len(got)-sum(count.values()))
