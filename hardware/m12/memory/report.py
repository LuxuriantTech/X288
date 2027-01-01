"""Generate the English, grayscale X288 package and architecture review."""

from pathlib import Path
import math
import csv
import json
import re
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from mechanical.geometry import build, SPECS, test

ROOT = Path(__file__).resolve().parent


def read(p):
    return json.loads((ROOT / p).read_bytes())


def rows(p):
    return list(csv.DictReader((ROOT / p).read_text(encoding="utf-8").splitlines()))


def fmt(n):
    return f"{float(n):,.3f}".rstrip("0").rstrip(".")


for alias, file in dict(
    r="Sans-Regular", b="Sans-Bold", m="Sans-Medium", s="Sans-SemiBold", t="Mono-Medium"
).items():
    fm.registerFont(TTFont(alias, str(ROOT / "docs/fonts" / ("IBMPlex" + file + ".ttf"))))
W, H = A4
L, R = 43, W - 43
D = R - L
PDF = ROOT / "X288-Local-Memory-EN.pdf"
c = canvas.Canvas(str(PDF), pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  Local memory and physical architecture")
c.setSubject("Engineering study of M12 and M20, one logical compute GPU")
c.setAuthor("Ardoise X288")


def rect(x, y, w, h, fill=1, stroke=None, lw=0.7):
    c.setLineWidth(lw)
    if fill is not None:
        c.setFillGray(fill)
    if stroke is not None:
        c.setStrokeGray(stroke)
    c.rect(x, H - y - h, w, h, stroke=int(stroke is not None), fill=int(fill is not None))


def line(x, y, u, v, lw=0.6, gray=0.2):
    c.setStrokeGray(gray)
    c.setLineWidth(lw)
    c.line(x, H - y, u, H - v)


def txt(x, y, text, size=10, font="r", color=0.06, align="left", limit=None):
    text = str(text)
    w = fm.stringWidth(text, font, size)
    if limit is not None and w > limit + 0.1:
        raise ValueError((text, w, limit))
    c.setFillGray(color)
    c.setFont(font, size)
    x = x - w * {"left": 0, "mid": 0.5, "right": 1}[align]
    assert x > 12 and x + w < W - 12, (text, x, w)
    c.drawString(x, H - y, text)


def para(x, y, text, w=D, size=10.6, lead=14.9, font="r", limit=780, gray=0.1):
    out = []
    for word in text.split():
        if out and fm.stringWidth(out[-1] + " " + word, font, size) < w:
            out[-1] += " " + word
        else:
            out.append(word)
    assert y + (len(out) - 1) * lead <= limit, (num, y, len(out), limit, text)
    for i, t in enumerate(out):
        txt(x, y + i * lead, t, size, font, gray, limit=w)
    return y + len(out) * lead


def start(n, area, title, sub, sz=26):
    global num
    num = n
    c.bookmarkPage("page" + str(n))
    c.addOutlineEntry(title, "page" + str(n), level=0)
    txt(L, 37, "///   ARDOISE   /   X288", 10, "b")
    txt(R, 37, "HARDWARE STUDY     /     01 JAN 2027", 8, "t", 0.15, "right")
    line(L, 49, R, 49, 1.3, 0)
    txt(L, 74, f"{n:02d}   /   " + area.upper(), 8.7, "t")
    txt(L, 110, title, sz, "b", limit=D)
    para(L, 134, sub, size=11.2, lead=15.4, font="m", limit=167)


def end(note):
    line(L, 793, R, 793, 0.8, 0)
    txt(L, 811, note, 7.65, "t", limit=433)
    txt(R, 811, f"{num:02d}   /   11", 8.2, "t", align="right")
    c.showPage()


def head(y, title):
    txt(L, y, title, 14.4, "b", limit=D)
    line(L, y + 9, R, y + 9, 0.7, 0)


def table(y, widths, items, h=23, emph=(), left=(0,), size=9.6):
    assert abs(sum(widths) - D) < 0.5
    for i, row in enumerate(items):
        assert len(row) == len(widths)
        base = y + i * h
        if not i or i in emph:
            rect(L, base, D, h, 0.935 if i else 0.88)
        a = L
        for j, (w, v) in enumerate(zip(widths, row, strict=True)):
            moving = j in left
            txt(
                a + 6 if moving else a + w - 6,
                base + h / 2 + 3.3,
                v,
                size if i else min(size, 9.1),
                "s" if not i or i in emph else "r",
                0.03,
                "left" if moving else "right",
                w - 11,
            )
            a += w
        line(L, base + h, R, base + h, 0.5, 0.5 if i != len(items) - 1 else 0)
    return y + len(items) * h


def note(y, title, body, h=78):
    rect(L, y, D, h, 0.945)
    rect(L, y, 2, h, 0.08)
    txt(L + 12, y + 18, title, 10.8, "s", limit=D - 20)
    para(L + 12, y + 35, body, D - 24, 10.1, 13.4, limit=y + h - 7)


def leaders(points):
    for (x, y), (u, v) in zip(points, points[1:]):
        line(x, y, u, v, 0.7, 0.2)


def arrow(x, y, u, v):
    line(x, y, u, v, 0.95, 0.1)
    a = math.atan2(v - y, u - x)
    for ang in (a - 0.46, a + 0.46):
        line(u, v, u - 5 * math.cos(ang), v - 5 * math.sin(ang), 0.9, 0.1)


def block(x, y, w, h, title, detail="", dark=False):
    rect(x, y, w, h, 0.1 if dark else 0.97, 0.1)
    fg = 1 if dark else 0
    txt(x + w / 2, y + h / 2 + (0 if detail else 3), title, 10.4, "s", fg, "mid", w - 5)
    if detail:
        txt(x + w / 2, y + h / 2 + 12.3, detail, 8.35, "r", fg, "mid", w - 5)


def package(name, cx, cy, scale, full=False):
    parts = build(name)
    for p in parts:
        if p.kind not in ("substrate", "interposer", "logic", "memory"):
            continue
        x, y = cx + scale * p.x, cy - scale * p.y
        ww, hh = p.width * scale, p.depth * scale
        fill = {"substrate": 0.955, "interposer": 1, "logic": 0.08, "memory": 0.825}[p.kind]
        rect(x - ww / 2, y - hh / 2, ww, hh, fill, 0.13, 0.65)
        if p.kind in ("logic", "memory"):
            ink = 1 if p.kind == "logic" else 0
            txt(
                x,
                y + 2.7,
                p.ref,
                11.8 if p.kind == "logic" else (8.5 if full else 7),
                "t",
                ink,
                "mid",
            )
    return parts


config = read("docs/architecture.json")
variants = rows("model/variants.csv")
fit = rows("model/workloads.csv")
phy = read("mechanical/geometry.json")
old = read("mechanical/P06-projection.json")["projections"]["M20"]
cluster = read("system/results.json")["variants"]
learn = read("system/learning.json")["variants"]
engine = read("rtl/results.json")["variants"]
for name in SPECS:
    test(name, build(name))
assert old["front_origins_inside"] == 47
assert len(variants) == 5 and len(fit) == 70 and len(cluster) == len(learn) == 2
assert all(v["training_sse"][5] == v["heldout_sse"][5] == 0 for v in learn)

start(
    1,
    "Decision   /   Local memory",
    "How much memory fits on one GPU?",
    "X288 groups four compute dies and their memory under one software device. M12 is the first design to review with suppliers. M20 explores the upper end of a published packaging roadmap.",
    25.2,
)
package("M20", L + 148, 340, 2.24, True)
x = L + 313
for y, k, v, d in [
    (
        218,
        "01   /   FIRST DESIGN",
        "576 GB",
        "12 stacks of 48 GB. Start with one compute quadrant and three memory interfaces.",
    ),
    (
        339,
        "02   /   LARGER PACKAGE",
        "960 GB",
        "20 stacks of 48 GB. TSMC places a package of this scale on its 2028 roadmap.",
    ),
    (
        460,
        "03   /   CONDITIONAL",
        "1,280 GB",
        "20 stacks of 64 GB. Samsung describes this density as a plan. The combination is unqualified.",
    ),
]:
    line(x, y - 24, R, y - 24, 0.65, 0.25)
    txt(x, y - 9, k, 8.2, "t")
    txt(x, y + 22, v, 26, "b")
    para(x, y + 40, d, R - x, 10, 13, limit=y + 85)
txt(L, 510, "M20   /   TOP VIEW   /   124 × 132 mm SUBSTRATE", 8.2, "t")
txt(L, 529, "Black   Compute dies      Gray   Memory stacks", 9.2, "m")
head(579, "The physical decision")
para(
    L,
    610,
    "Keep the memory next to the compute dies inside the package. Put power conversion, host links and management on a separate carrier. More stacks add controller interfaces, signal routes and heat sources. Moving to a smaller transistor process alone cannot create more VRAM.",
    limit=662,
)
note(
    687,
    "What exists today",
    "The STEP files reserve mechanical space. A four-engine subset runs in simulation and has an FPGA routing estimate. The full GPU and its memory interfaces still require implementation and physical testing.",
    79,
)
end("Scope   /   One compute device, local DRAM only   /   Sources 01–07")

start(
    2,
    "Floorplan   /   Two package sizes",
    "What changes when eight stacks are added?",
    "Each compute die owns its neighboring memory. The inner edges face two other dies. The outer edges carry three memory interfaces on M12 and five on M20. Dimensions below are provisional.",
    23.3,
)
for i, (name, sc) in enumerate([("M12", 1.77), ("M20", 1.77)]):
    x = L + 123 + i * 263
    txt(x, 192, name + "    /    " + str(SPECS[name]["count"]) + " STACKS", 10, "t", align="mid")
    package(name, x, 325, sc)
    txt(x, 464, "100 × 100 mm" if i == 0 else "124 × 132 mm", 10.6, "m", align="mid")
head(499, "Footprint reservations at the same drawing scale")
table(
    515,
    [229, 140, 140],
    [
        ["Feature", "M12", "M20"],
        ["Compute die", "20 × 20 mm", "25 × 31 mm"],
        ["Interconnect rectangle", "70 × 70 mm", "84 × 96 mm"],
        ["Stack sites per quadrant", "2 + 1", "2 + 3"],
        ["HBM data signals per die", "6,144", "10,240"],
        ["Side edge per HBM interface", "20.00 mm", "10.33 mm"],
        ["Plate to regulator zone", "14 mm", "2 mm"],
    ],
    h=22,
)
para(
    L,
    699,
    "Each stack occupies a 12 mm square in this model, with a minimum 1 mm gap between die envelopes. Even when rectangles fit, a PHY macro can exceed the available edge or violate electrical reach. M20 needs its own die layout, substrate, board routing and cooling review. No HBM part is a drop-in upgrade.",
    size=10.7,
    lead=15,
    limit=773,
)
end("Layout source   /   mechanical/geometry.py and the two named STEP assemblies")


start(
    3,
    "Carrier   /   Mechanical integration",
    "Why the original board has to change",
    "Place the M20 package at the original P06 processor centre. Its outline covers 43 electronic component origins and four mounting positions. The design below reserves a new board outline.",
)
scale = 1.27
for item in build("M20"):
    if item.kind not in (
        "board",
        "power",
        "io",
        "clearance",
        "substrate",
        "interposer",
        "logic",
        "memory",
    ):
        continue
    x = L + 119 + item.x * scale
    y = 341 - item.y * scale
    fill = {
        "board": 0.985,
        "power": 0.77,
        "io": 0.93,
        "substrate": 1,
        "interposer": 0.91,
        "logic": 0.09,
        "memory": 0.65,
        "clearance": 1,
    }[item.kind]
    rect(
        x - item.width * scale / 2,
        y - item.depth * scale / 2,
        item.width * scale,
        item.depth * scale,
        fill,
        0.15,
        0.55,
    )
    if item.kind in ("logic", "power", "io"):
        name = {"VRW": "W", "VRE": "E", "ENTRY": "48 V", "PROT": "PROT", "MGT": "CTRL"}.get(
            item.ref, item.ref
        )
        txt(x, y + 2.3, name, 7.3, "t", 1 if item.kind == "logic" else 0, "mid")
txt(L + 119, 514, "180 × 240 mm   /   M20 CARRIER", 8, "t", align="mid")
x = L + 259
for j, (lab, body) in enumerate(
    [
        (
            "01   /   NORTH EDGE",
            "Reserve an input region, fault protection and management above the conversion stages. The 48 V entry is an interface target.",
        ),
        (
            "02   /   CENTRE",
            "The package sits between two regulator zones. A cold plate spans the logic and HBM. The 2 mm lateral allowance needs tolerance analysis.",
        ),
        (
            "03   /   SOUTH EDGE",
            "One host interface exposes a single device. Two peer zones reserve room for scaling. Clock and service areas flank the host connection.",
        ),
        (
            "04   /   OLD BOARD",
            "P06 measured 128 × 200 mm with a 96 mm square package. M20 would leave only 2 mm per side on the existing carrier.",
        ),
    ]
):
    y = 202 + j * 82
    txt(x, y, lab, 9, "t")
    para(x, y + 17, body, R - x, 10, 13, limit=y + 71)
head(554, "Vertical section through a compute die and two memory stacks")
for y, h, w, label, shade in [
    (578, 18, 266, "Cold plate", 0.8),
    (599, 5, 220, "Thermal interfaces", 0.15),
    (635, 9, 230, "Interposer and joints", 0.64),
    (648, 13, 270, "Substrate and standoff", 0.88),
    (666, 13, 300, "Carrier", 0.35),
]:
    xx = L + 150 - w / 2
    rect(xx, y, w, h, shade, 0.1, 0.4)
    line(xx + w + 3, y + h / 2, L + 333, y + h / 2, 0.45, 0.35)
    txt(L + 340, y + h / 2 + 3, label, 9.1, "m")
for xx, ww, label in [(40, 47, "HBM"), (92, 116, "Compute die"), (213, 47, "HBM")]:
    rect(L + xx, 608, ww, 23, 0.06 if xx == 92 else 0.85, 0.1, 0.5)
    txt(L + xx + ww / 2, 623, label, 9.5, "s", 1 if xx == 92 else 0, "mid")
para(
    L,
    710,
    "The section exaggerates layer height. The CAD stack reserves 16.7 mm from the PCB underside to the plate roof. Fittings, clamps and a backplate need additional space. The previous connector, protection and regulator-height defects remain open. No board is cleared for fabrication or power.",
    size=10.4,
    limit=770,
)
end("Projection   /   mechanical/P06-projection.json   /   469 footprint origins   /   Source 08")

start(
    4,
    "Execution   /   Proposed compute GPU",
    "From a host request to local memory",
    "One command processor dispatches work near its data. Each quadrant has compute clusters, local L2 slices and its own memory controllers. The diagram shows the proposed production path.",
)
block(150, 185, 295, 36, "Host submission rings", "One PCIe endpoint and four work queues", True)
arrow(298, 221, 298, 238)
block(
    150,
    239,
    295,
    36,
    "Command processor and memory manager",
    "Context checks, page tables and placement",
)
line(298, 275, 298, 290)
line(161, 290, 434, 290)
for col in range(2):
    cx = 161 + 273 * col
    arrow(cx, 290, cx, 304)
    block(
        cx - 104,
        305,
        208,
        38,
        "Q" + str(col) + "   /   Northern compute die",
        "SIMT cores, tensor pipes and local L2",
        True,
    )
    block(
        cx - 104,
        377,
        208,
        38,
        "Q" + str(col + 2) + "   /   Southern compute die",
        "SIMT cores, tensor pipes and local L2",
        True,
    )
    arrow(cx - 10, 343, cx - 10, 376)
    arrow(cx + 10, 377, cx + 10, 344)
    # Both north and south domains have their own controllers.
    xx = L + 2 if col == 0 else R - 2
    leaders(
        [
            (cx + (-104 if col == 0 else 104), 324),
            (xx, 324),
            (xx, 445),
            (cx - 28 if col == 0 else cx + 28, 445),
        ]
    )
    arrow(cx - 28 if col == 0 else cx + 28, 445, cx - 28 if col == 0 else cx + 28, 463)
    arrow(cx, 415, cx, 463)
    block(
        cx - 104,
        464,
        208,
        39,
        "Two private controller groups",
        "One per die. Three or five PHYs each.",
    )
    arrow(cx, 503, cx, 518)
    block(cx - 104, 519, 208, 31, "6 or 10 local HBM stacks")
for y in (320, 392):
    arrow(265, y, 330, y)
    arrow(330, y + 9, 265, y + 9)
head(589, "Compute and memory targets")
table(
    605,
    [245, 132, 132],
    [
        ["Proposed resources", "M12", "M20"],
        ["Clusters per die × cores per cluster", "8 × 8", "12 × 8"],
        ["SIMT cores across the package", "256", "384"],
        ["Matrix pipes / vector lanes", "512 / 32,768", "768 / 49,152"],
        ["Register files / shared memory / L2", "64 / 32 / 128 MiB", "96 / 48 / 256 MiB"],
    ],
    h=21.5,
)
para(
    L,
    736,
    "Each core targets 32-thread warps, BF16 tiles with FP32 accumulation and packed inference weights. Die area, available SRAM macros, achievable clock speeds and physical routing may reduce the counts.",
    size=10.2,
    lead=14.1,
    limit=773,
)
end("Architecture target   /   See docs/Architecture.md for the reduced prototype boundary")

start(
    5,
    "Process   /   Fabrication choices",
    "Where the 2 nm process belongs",
    "The proposed N2 node applies to the compute logic. Memory cells, the logic base under each stack, the interposer and the printed circuit board follow different manufacturing processes.",
)
for k, (label, desc) in enumerate(
    [
        (
            "Compute dies  /  Candidate N2",
            "TSMC reports volume production of its first nanosheet N2 process. X288 still needs foundry access, standard cells, SRAM compilers and physical interfaces qualified on that node. [01]",
        ),
        (
            "Memory  /  Stacked DRAM",
            "Samsung’s 48 GB HBM4E sample uses twelve 1c DRAM layers and a 4 nm logic base. Its planned 64 GB stack has sixteen layers. X288 has no supply agreement. [03]",
        ),
        (
            "Packaging  /  2.5D interconnect",
            "Wide buses connect logic and HBM. TSMC’s 20-stack example targets 2028. Bump escape, stitching, die reach and stress still need engineering checks. [02]",
        ),
        (
            "Carrier  /  Electrical routing",
            "The substrate connects the package to the board. The board supplies local power, host connections and control. The HBM buses stay inside the package. High-speed links need channel models and test coupons.",
        ),
    ]
):
    y = 198 + k * 95
    rect(L, y - 12, 32, 32, 0.08)
    txt(L + 16, y + 9, f"{k + 1:02d}", 11, "t", 1, "mid")
    txt(L + 46, y, label, 13.3, "b")
    para(L + 46, y + 19, desc, D - 46, 10.4, 14.4, limit=y + 70)
head(592, "What can be sourced or investigated?")
table(
    608,
    [143, 172, 194],
    [
        ["Part or process", "Published status", "Decision for X288"],
        ["36 GB HBM4", "Documented product [05]", "Compare a separate M12 build"],
        ["32 GB HBM4E", "Early production [04]", "Lower density than the target"],
        ["48 GB HBM4E", "Samples [03, 04]", "Request a qualification path"],
        ["64 GB HBM4E", "Planned [03]", "Conditional capacity only"],
    ],
    h=22,
    left=(0, 1, 2),
    size=9.35,
)
para(
    L,
    743,
    "A supplier’s fastest memory does not set the speed of the whole path. A published Cadence PHY example supports up to 12.8 Gb/s. A 14 Gb/s design requires a compatible implementation. [07]",
    size=10.2,
    lead=13.8,
    limit=778,
)
end("Supplier statements   /   URLs on page 11   /   Process selection is provisional")


start(
    6,
    "Memory   /   Capacity and throughput",
    "Why more stacks can stop helping",
    "Each stack contributes 2,048 data lines. Capacity is the sum of the stack densities. The peak data rate is the line count times the rate per line, converted to bytes. Neither quantity predicts application speed.",
)
head(190, "Nominal capacity and the 90% planning budget")
table(
    205,
    [111, 78, 79, 71, 82, 88],
    [["Configuration", "GB", "Budget GB", "Gb/s / pin", "Pin TB/s", "Local TB/s"]]
    + [
        [
            r["variant"].replace("x", " × ") + " GB",
            fmt(r["nominal_GB"]),
            fmt(r["budget_GB"]),
            fmt(r["per_pin_Gbps"]),
            fmt(r["peak_TBps"]),
            fmt(r["local_75_TBps"]),
        ]
        for r in variants
    ],
    h=23,
    emph=(3, 4),
)
para(
    L,
    365,
    "The first two rows use HBM4. The others assume HBM4E at 14 Gb/s. Local rates assume 75% of peak. The two 20-stack cases have the same pin ceiling. Denser chips increase capacity alone. At 12.8 Gb/s their ceiling falls to 65.536 TB/s.",
    size=10.4,
    limit=406,
)
head(436, "M20 payload ceilings for different access patterns")
traffic = {
    row["pattern"]: float(row["payload_limit_TBps"])
    for row in rows("model/traffic.csv")
    if row["variant"] == "20x48" and row["efficiency_pct"] == "75"
}
for j, (key, label) in enumerate(
    [
        ("local", "All local"),
        ("local_75pct", "75% local"),
        ("uniform", "Uniform across dies"),
        ("opposite", "Opposite die"),
        ("stack0", "All reads to one stack"),
    ]
):
    y = 463 + j * 26
    v = traffic[key]
    txt(L, y + 9, label, 10.2, "m")
    rect(L + 132, y, 294, 11, 0.92)
    rect(L + 132, y, 294 * v / 55, 11, 0.08 if j < 2 else 0.5)
    txt(R, y + 9, fmt(v) + " TB/s", 9.6, "t", align="right")
para(
    L,
    611,
    "The 2 × 2 mesh model allows 2 TB/s in each direction per edge. With balanced remote destinations, at least 77.68% of bytes must stay local to reach 53.76 TB/s. The model omits queue delays, computation and protocol overhead.",
    limit=662,
)
note(
    682,
    "A placement experiment with the same 512 MiB of data",
    "Four readers accessed the same set of 2 MiB pages under two allocations. Assigning physical pages to the consuming quadrant removed 512 MiB of cumulative link traffic in this private-read example. Reductions and shared tensors can still require remote access.",
    92,
)
end("Model   /   model/traffic.csv and docs/architecture.json   /   No measured link rates")

start(
    7,
    "Applications   /   Inference and training",
    "Which models fit on a single device?",
    "Use decimal gigabytes and hold back 10% of nominal capacity. The 405-billion-parameter example assumes 126 layers, eight key/value heads per layer, 128 components per head and a BF16 KV cache.",
)
head(193, "Memory needed before additional workspace")
work = [
    ("Qwen3-8B", "W4+metadata", 8192),
    ("Qwen3-8B", "training_states", 0),
    ("405B-like", "W4+metadata", 131072),
    ("405B-like", "BF16", 32768),
    ("405B-like", "BF16", 131072),
    ("405B-like", "training_states", 0),
]
tabledata = [["Model", "Storage", "Context", "Required GB", "First fit"]]
for model, kind, n in work:
    matches = [
        r for r in fit if (r["model"], r["mode"], int(r["context_tokens"])) == (model, kind, n)
    ]
    assert len(matches) == 5
    ok = next((r for r in matches if r["within_budget"] == "True"), None)
    cap = next((r["nominal_GB"] for r in variants if ok and r["variant"] == ok["variant"]), None)
    tabledata.append(
        [
            model,
            {"training_states": "Training states", "W4+metadata": "W4 + metadata", "BF16": "BF16"}[
                kind
            ],
            f"{n:,}" if n else "n/a",
            f"{int(matches[0]['total_bytes']) / 1e9:,.3f}",
            f"{int(cap):,} GB" if cap else "None",
        ]
    )
table(208, [104, 106, 84, 108, 107], tabledata, h=23, left=(0, 1), emph=(4, 5))
para(
    L,
    393,
    "First fit means the smallest of the five cases on page 6 within the assumed budget. The 288 GB comparison is included. Only 12-stack and 20-stack packages have new CAD models. An allocation can still fail if runtime overhead exceeds the reserve.",
    limit=447,
)
head(476, "Why 960 GB can be enough at 32k and insufficient at 131k")
for i, (key, kv) in enumerate([("32,768 tokens", 16.911433728), ("131,072 tokens", 67.645734912)]):
    y = 508 + i * 48
    txt(L, y, key, 10.6, "s")
    x = L + 104
    length = D - 105
    rect(x, y - 11, length, 13, 0.91)
    rect(x, y - 11, length * 810 / 960, 13, 0.11)
    rect(x + length * 810 / 960, y - 11, length * kv / 960, 13, 0.55)
    off = x + length * 0.9
    line(off, y - 16, off, y + 6, 1.3, 0)
    txt(x, y + 17, f"810 GB weights  +  {kv:.3f} GB KV  =  {810 + kv:.3f} GB", 8.6, "t")
txt(R, 602, "Vertical marker   /   864 GB budget", 8.3, "t", align="right")
para(
    L,
    627,
    "One 131,072-token sequence exceeds the M20 960 GB planning budget by 13.646 GB. The conditional 1,280 GB option clears it. W4 with scale metadata also changes the fit, with a separate accuracy trade-off.",
    size=10.5,
    limit=674,
)
note(
    690,
    "Training uses a different memory budget",
    "At 16 bytes per parameter, 405B needs 6,480 GB for weights, gradients and optimizer state before activations. Even the largest case needs at least six such devices for these states alone at the 90% budget.",
    83,
)
end("Capacity model   /   model/workloads.csv   /   A fit is not a successful model run")

start(
    8,
    "Prototype   /   Executable hardware logic",
    "What the simulation actually tested",
    "Four small SystemVerilog engines share a round-robin arbiter. The CPU submits integer dot products and scaled updates. A sparse memory model stores words by stack number and local byte address.",
)
for i in range(4):
    x = L + i * 130
    block(x, 183, 119, 38, "Engine " + str(i), "4 × INT16 lanes", True)
    line(x + 59.5, 221, x + 59.5, 234)
line(L + 59.5, 234, L + 449.5, 234)
arrow(W / 2, 234, W / 2, 249)
block(131, 250, 333, 35, "Round-robin arbiter", "One outstanding transfer across all four engines")
arrow(W / 2, 285, W / 2, 301)
block(
    131,
    302,
    333,
    35,
    "Behavioral stack memory",
    "64-bit data port   /   41-bit physical byte address",
)
head(377, "Independent checks")
table(
    392,
    [325, 184],
    [
        ["Test", "Evidence"],
        [
            "Single-engine mapper comparisons across five variants",
            f"{sum(v['mapped'] for v in engine.values()):,}",
        ],
        [
            "Checked single-engine transfers across five variants",
            f"{sum(v['transfers'] for v in engine.values()):,}",
        ],
        ["Cluster responses per configuration", f"{cluster[0]['responses']:,}"],
        ["Contested grants per configuration", f"{cluster[0]['contested_grants']:,}"],
        ["Distinct stack IDs reached by the cluster", "12 / 12 and 20 / 20"],
    ],
    h=20.8,
)
para(
    L,
    539,
    "The cluster tests exercised stalls, response ownership, rejected commands, memory errors, joint resets and the upper address boundary. Only 1,601 sparse words were needed per configuration. No physical HBM was installed.",
    size=10.25,
    lead=14.1,
    limit=578,
)
head(606, "Learning a four-by-four integer matrix")
table(
    620,
    [151, 51, 51, 51, 51, 51, 51, 52],
    [
        ["Epoch", *map(str, range(7))],
        ["Training error", *[f"{v:,}" for v in learn[0]["training_sse"]]],
        ["Held-out error", *[f"{v:,}" for v in learn[0]["heldout_sse"]]],
    ],
    h=21.4,
)
para(
    L,
    709,
    "Each configuration executed 320 dot and 96 update commands. The CPU scheduled the work and calculated gradients. The engines recovered all 16 target weights by epoch five. The table shows sums of squared errors on a noiseless example. This result cannot predict transformer convergence or GPU speed.",
    size=10.5,
    lead=14.2,
    limit=777,
)
end("Evidence   /   rtl/results.json   /   system/results.json   /   system/learning.json")


fpga = read("fpga/results.json")
paths = fpga["builds"]
assert [v["route"]["meets_internal_target"] for v in paths.values()] == [False, False, True]
start(
    9,
    "Prototype   /   FPGA timing",
    "The cost of a faster address path",
    "A small FPGA experiment compares three ways to find a memory stack and a byte offset. Each build uses the same four engines and on-chip RAM. Only the twelve-stack configuration went through placement and routing.",
)
head(193, "Estimated internal clock after routing")
labels = ["Direct division", "Reciprocal", "Shared, two stages"]
bar_x, scale = L + 116, 5.1
for i, (label, record) in enumerate(zip(labels, paths.values(), strict=True)):
    y = 235 + 31 * i
    mhz = record["route"]["estimated_mhz"]
    txt(L, y, label, 10.1, "m", limit=112)
    rect(bar_x, y - 11.5, mhz * scale, 14, 0.1 if i == 2 else 0.59)
    txt(R, y, f"{mhz:.2f} MHz", 9.7, "t", align="right")
goal = bar_x + scale * fpga["target_mhz"]
line(goal, 217, goal, 308, 1, 0.1)
txt(goal, 324, "50 MHz target", 8.5, "t", align="mid")
para(
    L, 352,
    "The direct path ran from an engine register to the RAM write enable. A constant multiply shortened the division. Sharing one mapper after arbitration and registering its input and output moved the limiting path between two registers.",
    size=10.4, lead=14.1, limit=397,
)
head(425, "What changes at the same clock?")
items = [["Address path", "Logic cells", "Registers", "Multipliers", "Host wait cycles"]]
for label, row in zip(labels, paths.values(), strict=True):
    used = row["route"]["used"]
    items.append([label, f"{used['TRELLIS_COMB']:,}", f"{used['TRELLIS_FF']:,}",
                  str(used["MULT18X18D"]), str(row["host"]["12x48"]["wait_cycles"])])
table(443, [138, 82, 82, 88, 119], items, h=22.3, emph=(3,))
para(
    L, 558,
    "The staged link needs two extra cycles per transfer. The host test includes RAM reads, writes, vector commands, faults and reset. All three builds passed 156 checks with twelve stacks and 188 with twenty. Each stack exposes just 512 bytes in this test.",
    size=10.4, lead=14.4, limit=602,
)
fitcycles = fpga["link_fit"][0]
para(
    L, 623,
    f"In the separate learning simulation on page 8, the same updates took {fitcycles['direct_cycles']:,} cycles with the original link and {fitcycles['staged_cycles']:,} with the staged link. Both recovered the same weights. A faster clock alone cannot establish application throughput.",
    size=10.4, lead=14.4, limit=667,
)
note(
    693,
    "Scope of the timing result",
    "ECP5-85K, CABGA381, speed grade 8, seed 288. Inputs and outputs lack board timing constraints. The estimate covers an internal FPGA clock. No board was programmed and no physical HBM or N2 silicon was tested.",
    83,
)
end("Placement reports   /   fpga/results.json and three nextpnr reports in fpga/")


start(
    10,
    "Engineering review   /   Risks",
    "What would allow a fabrication decision?",
    "The first useful physical milestone is a routed quadrant. It must include the SRAM macros, three memory interfaces and both neighboring die links. A clean rectangle drawing cannot establish feasibility.",
    23.8,
)
head(192, "A power sensitivity calculation")
table(
    209,
    [251, 129, 129],
    [
        ["Assumption at full data pin activity", "M12 at 14 Gb/s", "M20 at 14 Gb/s"],
        ["Memory path at 0.5 pJ per bit", "172.03 W", "286.72 W"],
        ["Memory path at 1.0 pJ per bit", "344.06 W", "573.44 W"],
        ["Memory path at 2.0 pJ per bit", "688.13 W", "1,146.88 W"],
    ],
    h=22,
)
para(
    L,
    320,
    "A 120 kW rack with 72 devices and 25% held for shared equipment allows 1,250 W per module. At the middle assumption M20 leaves about 677 W for other loads. The energy coefficients and utilization are hypothetical. This does not establish a module power rating or compliance with the rack goal.",
    limit=383,
)
head(405, "Evidence required in sequence")
for j, (lab, body) in enumerate(
    [
        (
            "01   /   SUPPLY",
            "Get a foundry kit, SRAM compiler, PHY abstracts, known-good stack drawings, reliability limits, test coverage and pricing per good assembly.",
        ),
        (
            "02   /   LOGIC",
            "Implement the ISA, floating-point operators, caches, virtual memory, link protocols, firmware, driver and compiler. Verify model accuracy and recovery.",
        ),
        (
            "03   /   LAYOUT",
            "Place and route one full M12 quadrant. Close timing, power integrity, clock distribution, test insertion, electrical checks and mask verification.",
        ),
        (
            "04   /   MODULE",
            "Validate a passive interconnect coupon and thermal mock-up. Obtain package, connector, protection, cooling, channel and board sign-off.",
        ),
        (
            "05   /   SILICON",
            "After approval, fabricate and probe dies, assemble known-good parts, run production tests and validate actual workloads, wall power and cost.",
        ),
    ]
):
    y = 440 + 54 * j
    txt(L, y, lab, 9.3, "t")
    para(L + 110, y, body, D - 110, 10.05, 13.2, limit=y + 39)
note(
    710,
    "Stop at the first failed gate",
    "No foundry order, production BOM, energized board or chip is available. Neither X288 package has demonstrated an advantage over Blackwell or Vera Rubin.",
    66,
)
end("Review gates   /   docs/Physical-design.md and docs/Components.csv")

start(
    11,
    "Evidence   /   Reproduction",
    "How to inspect the design",
    "Open the offline explorer to compare layouts and memory densities. The package also contains editable STEP solids, source code, raw test summaries and the assumptions behind every calculation.",
)
head(190, "Selected primary sources")
links = re.findall(
    r"\| (\d\d) \| \[(.*?)\]\((https://[^)]+)\)",
    (ROOT / "docs/Sources.md").read_text(encoding="utf-8"),
)
assert len(links) == 10
captions = [
    "TSMC    /    N2 process and production status",
    "TSMC    /    2026 symposium and 20-stack roadmap",
    "Samsung    /    HBM4E stack densities and sampling",
    "SK hynix    /    32 GB early production and 48 GB sampling",
    "Micron    /    HBM4 capacity and data pins",
    "AMD    /    MI455X twelve-stack precedent",
    "Cadence    /    HBM4E interface example",
    "X288    /    Original P06 board and constraints",
    "X288    /    Software measurements on RTX 4070 Ti",
    "X288    /    Model profiles for byte accounting",
]
for i, (ref, label, url) in enumerate(links):
    y = 220 + i * 25.8
    txt(L, y, ref, 9.1, "t")
    txt(L + 35, y, captions[i], 10.75, "m", limit=386)
    txt(R, y, "View source", 8.6, "t", align="right")
    line(R - 57, y + 2, R, y + 2, 0.5)
    line(L, y + 8, R, y + 8, 0.38, 0.72)
    c.linkURL(url, (L, H - y - 5, R, H - y + 12), relative=0, thickness=0)
head(495, "Reproduce the accounting and the hardware tests")
para(
    L,
    525,
    "Run these commands from the extracted project root. The first two need only Python. The last three use Icarus Verilog and vvp. The FPGA guide explains how to rerun placement and routing.",
    limit=576,
)
rect(L, 577, D, 111, 0.94)
for i, s in enumerate(
    [
        "python -B audit.py",
        "python -B architecture.py --check",
        "python -B audit.py --rtl",
        "python -B system/learn.py --check system/learning.json",
        "python -B fpga/verify_lab.py",
    ]
):
    txt(L + 12, 598 + i * 18.1, s, 9, "t")
para(
    L,
    718,
    "Source review on 1 January 2027. Supplier plans can change. Review the current operating limits and drawings before selecting parts. Local references and the scope of each citation are in docs/Sources.md.",
    limit=768,
)
end("X288   /   End of engineering review   /   No fabrication authorization")
c.save()
print(PDF.name, num, PDF.stat().st_size)
