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
from pypdf import PdfReader, PdfWriter
from io import BytesIO
import argparse
import sys
import subprocess
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parent/"board"))
import layout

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
    fm.registerFont(TTFont(alias, str(ROOT / "memory/docs/fonts" / ("IBMPlex" + file + ".ttf"))))
W, H = A4
L, R = 43, W - 43
D = R - L
PDF = ROOT / "X288-M12-R1-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R1 carrier and compute package")
c.setSubject("Engineering design review and electrical sheets")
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
    txt(R, 37, "M12   /   R1       01 JAN 2027", 8, "t", 0.15, "right")
    line(L, 49, R, 49, 1.3, 0)
    txt(L, 74, f"{n:02d}   /   " + area.upper(), 8.7, "t")
    txt(L, 110, title, sz, "b", limit=D)
    para(L, 134, sub, size=11.2, lead=15.4, font="m", limit=167)


def end(note):
    line(L, 793, R, 793, 0.8, 0)
    txt(L, 811, note, 7.65, "t", limit=433)
    txt(R, 811, f"{num:02d}   /   10", 8.2, "t", align="right")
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



die=read("die/results.json")
rt=read("rtl/results.json")
routes=read("board/routing.json")
body=read("mechanical/assembly.json")
power=read("engineering/screen.json")
cases=power["cases"]
feed=read("die/feed.json")
d=layout.build()
zones=rows("die/M12-zones.csv")
assert not die["signoff"] and not routes["fabrication_allowed"]


def box(x,y,w,h,title,small="",black=False):
    rect(x,y,w,h,.10 if black else .96,.14)
    col=1 if black else .04
    txt(x+w/2,y+h/2+(0 if small else 3),title,10.4,"s",col,"mid",w-8)
    if small:
        txt(x+w/2,y+h/2+12.3,small,8.35,"r",col,"mid",w-6)


def chip(cx,cy,s):
    for p in zones:
        if p["kind"] not in ("substrate","interposer","memory","logic"):
            continue
        x,y=cx+float(p["x"])*s, cy-float(p["y"])*s
        a,b=float(p["width"])*s,float(p["depth"])*s
        col={"substrate":.94,"interposer":1,"memory":.80,"logic":.075}[p["kind"]]
        rect(x-a/2,y-b/2,a,b,col,.1,.52)
        if p["kind"]=="logic" or (p["kind"]=="memory" and num==1):
            txt(x+(5 if num==6 and p["ref"]=="Q0" else 0),y+3,p["ref"],8.7,"t",1 if col<.5 else 0,"mid",a-2)


def carrier(cx,cy,s,side,signals=False):
    rect(cx-90*s,cy-120*s,180*s,240*s,.98,.08,.82)
    for p in d["components"]:
        if p["side"]!=side:
            continue
        x,y,a,b=cx+s*p["x"],cy+s*p["y"],s*p["w"],s*p["h"]
        big=p["ref"]=="U1" or side=="B"
        rect(x-a/2,y-b/2,a,b,.11 if big else .85,.15,.4)
        if a>17 and b>10:
            txt(x,y+2.6,p["ref"],7.6,"t",1 if big else .05,"mid",a-2)
    if signals:
        for n,i,w,x,y,a,b in d["traces"]:
            if i==0:
                line(cx+s*x,cy+s*y,cx+s*a,cy+s*b,.28,.16)
    for x,y,z in d["fixings"]:
        c.setStrokeGray(.1)
        c.setFillGray(1)
        c.circle(cx+s*x,H-cy-s*y,z/2*s,stroke=1,fill=1)


start(1,"Decision   /   Architecture and hardware",
      "X288 M12   /   576 GB on one GPU",
      "R1 groups four compute dies and twelve memory stacks in a 100 mm square package. The carrier uses an internal model for all routed contacts. The design still requires foundry, supplier and laboratory approval.")
chip(193,342,2.95)
for y,t,b,a in [
    (210,"01   /   LOCAL MEMORY","576 GB","12 stacks of 48 GB each. The 10% planning reserve leaves 518.4 GB."),
    (313,"02   /   COMPUTE","4 × 400 mm²","Each die reserves 64 cores, three HBM interfaces and two die links."),
    (416,"03   /   CARRIER","24 layers","The 180 × 240 mm PCB puts 16 regulator blocks directly under the GPU.")]:
    line(365,y-14,R,y-14)
    txt(365,y,t,8.25,"t")
    txt(365,y+26,b,19.5,"b",limit=183)
    para(365,y+45,a,R-365,9.95,13.2,limit=y+87)
txt(L,516,"U1   /   TOP VIEW      BLACK   COMPUTE      GRAY   HBM4E",8.0,"t")
head(556,"What passed, and what remains open")
para(L,585,"The board passes the enabled KiCad checks. The simulated memory fabric returns the expected INT8 results. A provisional set of shapes fits in each 20 × 20 mm outline, with no spare width on the two-interface HBM edge. No measured X288 performance, production masks or approved bill of materials exist.",limit=652)
note(682,"Decision   /   Hold fabrication, connection and power-up",
     "Request one N2 quadrant with real memory and interface macros. In parallel, qualify a vertical power module and extract the package-to-host channel. The electrical appendix contains 37 sheets of abstract terminals.",89)
end("Ardoise X288   /   Hardware revision R1   /   Independent of the CUDA performance release")

start(2,"Carrier   /   Physical layout","The new board, front and rear",
      "The old P06 carrier reserved a 96 mm package on a 128 × 200 mm board. R1 moves to a larger outline, separates the host and peer connections and routes power vertically through the board.")
for x,label,side in [(163,"FRONT   /   SIGNAL ESCAPE","F"),(429,"REAR   /   SAME TOP-VIEW AXES","B")]:
    txt(x,195,label,8.7,"t",align="mid")
    carrier(x,355,1.19,side,side=="F")
head(530,"Reading the layout")
for i,(label,text) in enumerate([
    ("NORTH","J1 receives the 48 V feed. U2 reserves protection and inrush control. U3 and U4 supply the 12 V bus. U5 needs independent protection for management power."),
    ("CENTRE","U1 holds the compute package. U20 to U35 are backside supply blocks with 169 aligned output and return contacts each. Both sides need cooling."),
    ("SOUTH","J2 carries sixteen transmit pairs, sixteen receive pairs and the reference clock. J3 and J4 reserve eight additional differential pairs each.")]):
    y=565+58*i
    txt(L,y,label,9.2,"t")
    para(L+84,y,text,D-84,10.1,13.7,limit=y+42)
line(L,735,R,735)
para(L,757,"The contact patterns are custom reservations. The connector, protection, conversion and regulator functions still require real components, vendor layouts and individual schematics.",size=9.9,lead=13,limit=778)
end("Layout source   /   board/layout.py   /   board/kicad   /   Explore-M12.html")

start(3,"Silicon   /   N2 feasibility","Will the compute logic fit at 2 nm?",
      "The trial floorplan fits geometrically. The figures depend on assumed cell sizes, bank efficiency and interface dimensions. A process design kit and a complete mapped netlist are still required.")
rect(L,193,241,241,.945,.14)
for p in rows("die/floorplan.csv"):
    if p["die"]!="Q2":
        continue
    x,y,a,b=[float(p[k])*12.05 for k in ("x","y","w","h")]
    col={"HBM":.075,"link":.21,"controller":.54,"adapter":.63,"host":.33,
         "uncore":.76,"tensor":.64,"vector":.83,"RF":.40,"L2":.42}.get(p["kind"],.90)
    rect(L+x,434-y-b,a,b,col,.20,.14)
    if p["kind"] in ("HBM","host","link"):
        txt(L+x+a/2,434-y-b/2+2,"P" if p["kind"]=="host" else p["name"],6.2,"s",1,"mid",a-1)
txt(L,454,"Q2    /    20 × 20 mm    /    HOST ENABLED",8.15,"t")
for i,(k,vv) in enumerate([
    ("ONE DIE","mm²"),("HBM and controllers","64.80"),("Die links and adapters","44.00"),
    ("Host and central functions","38.04"),("Routing and power","47.59"),("SRAM envelopes","41.84"),
    ("Logic with utilization loss","107.68"),("Free area inside core tiles","10.25"),
    ("Unassigned fragments","22.16"),("Seal exclusion","23.64"),("Total","400.00")]):
    y=207+i*23
    txt(306,y,k,9.75,"s" if i in (0,10) else "r",limit=184)
    txt(R,y,vv,9.8,"t",align="right")
    line(306,y+7,R,y+7,.4,.52)
head(495,"The narrowest margin is at the memory interfaces")
para(L,524,"Two 9.0 mm interfaces share one edge. The seal takes 0.6 mm, the two corners 0.8 mm and the gap 0.6 mm. The sum is exactly 20 mm. Even 0.1 mm of additional width on each interface breaks the layout. There is no edge margin to trade for a larger PHY.",limit=585)
para(L,609,"Only 79 of 288 core scenarios and 105 of 648 edge scenarios pass the respective screens. These are counts of design choices, not probabilities. Each core has 0.1601 mm² of local spare area in the selected trial. A second full register-file copy breaks that budget.",limit=662)
note(690,"Foundry inputs still needed","TSMC reports a 38.1 Mb/mm² dense SRAM research macro. The model discounts that figure by bank type. Real compiler outlines, legal orientations, power grids and clock-corner results determine the answer.",82)
end("Evidence   /   die/floorplan.csv   /   die/results.json   /   Sources 01-03")

start(4,"Compute   /   BF16 data flow","Feeding both matrix pipelines",
      "Two matrix pipes per core would consume 512 fresh operand bytes per issue. The trial panel banks provide 16 bytes per tick. The proposed schedule reuses operands to address this 32-fold shortfall.")
box(L,194,510,37,"L2 staging","64 × 64 matrix A    /    64 × 256 matrix B    /    BF16",True)
for x,t,sml in [(L,"Register file","4 KiB double buffer for A"),(L+264,"Shared memory","32 KiB of B across 32 banks")]:
    arrow(x+122,232,x+122,249)
    box(x,251,245,40,t,sml)
    arrow(x+122,292,x+122,310)
box(L,312,509,40,"Two matrix pipes with local accumulation","128 B per issue from registers    /    256 B from shared memory")
arrow(W/2,353,W/2,371)
box(L,373,509,37,"64 × 256 output","16,384 FP32 values compared with an independent integer reference",True)
head(450,"Time spent staging, computing and draining")
schedules=feed["schedules"]
table(468,[96,83,86,67,80,97],[["Feedback","Preload","Compute","Drain","Total ticks","Slot use"]]+[
    [str(a["feedback_ticks"])+" tick"+("s" if a["feedback_ticks"]>1 else ""),
     str(a["preload_ticks"]),f"{a['compute_ticks']:,}",str(a["drain_tail_ticks"]),
     f"{a['total_ticks']:,}",f"{100*a['ideal_slot_fraction']:.2f}%"] for a in schedules],h=21.4)
para(L,588,"The Python schedule reconstructs every output exactly on bounded integer-valued BF16 fixtures. At one tick of accumulator feedback, 896 ticks go into preload before 512 compute ticks and 16 final store ticks. Longer feedback makes issue less frequent.",limit=650)
note(677,"Implementation cost","Every shared-bank read port is occupied at issue. A further 4 KiB of local FP32 state and its control paths must fit in the remaining cell area. The experiment does not verify general floating-point rounding, an RTL tensor core or timing on N2.",95)
end("Data flow   /   die/Feed.md and die/feed.json   /   Schedule model only")


start(5,"Execution   /   Tested RTL","Twelve banks, four simultaneous ports",
      "The M12 address map exposes exactly 576,000,000,000 bytes. It stripes 256-byte lines across three banks in each of four quadrants. The memory behind the ports is simulated.")
for i in range(4):
    x=L+130*i
    box(x,194,119,36,"Port "+str(i),"8 × INT8 lanes",True)
    arrow(x+59,231,x+59,249)
box(L,251,509,40,"Four-to-twelve request fabric","Independent bank arbitration, stall handling and response ownership")
for i in range(4):
    x=L+130*i
    arrow(x+59,292,x+59,310)
    for j in range(3):
        rect(x+40*j,311,38,28,.91,.2)
        txt(x+40*j+19,329,f"H{3*i+j:02d}",9,"t",align="mid")
    txt(x+59,360,"144 GB",9,"t",align="mid")
para(L,395,"The last 8 MiB group would exceed a bank if all four stripes kept their normal size. The decoder shortens each final quadrant stripe to 1,155,072 bytes. Tests probe 44,555 addresses and 6,150 cycles of stalls, errors and cancellation.",size=10.4,limit=445)
head(470,"Same signed 32 × 512 matrix, different access patterns")
table(488,[227,86,97,99],[["Mode","Cycles","Peak issues","CPU match"],
    ["Serialized requests","8,272","1","32 / 32"],["Shared vector","4,242","4","32 / 32"],
    ["Replicated vector","2,080","4","32 / 32"]],h=22,emph=(3,))
para(L,605,"With replicated inputs the simulated system needs 25.1% of the serialized cycle count. Replication takes extra storage. The bank model supplies one-cycle responses and excludes HBM timing, refresh and package effects.",limit=662)
note(687,"What ran in hardware description language","The SystemVerilog top performs 16,384 integer multiply-accumulates. Yosys reports 48,593 generic primitives for this subset. The BF16 schedule on page 4 is a separate software model. Neither experiment predicts tokens per second.",85)
end("RTL   /   rtl/m12_map.sv   /   rtl/m12_fabric.sv   /   rtl/m12_gemv.sv")

start(6,"Host interface   /   Routing","A shorter route to the host connector",
      "R1 moves the active endpoint from the northwest die to Q2 in the southwest. The board keeps a straight south-facing contact field. The other three host blocks are disabled.")
chip(177,323,2.52)
for x,y,t in [(-19.5,15.25,"Q0"),(-19.5,-15.25,"Q2")]:
    a,b=177+x*2.52,323-y*2.52
    c.saveState()
    if t=="Q0":
        c.setDash(2.5,2)
    for q in (-32,32):
        line(a,b,177+q*2.52,323+48*2.52,2.5,1)
        line(a,b,177+q*2.52,323+48*2.52,1.1,.10)
    c.restoreState()
for j in range(33):
    rect(177+(j-16)*5.04-1.6,442,3.2,4,.1)
txt(177,469,"DASHED   Q0   /   SOLID   Q2",8.5,"t",align="mid")
for i,(k,data) in enumerate([("Q0   /   EARLIER STUDY","Q0"),("Q2   /   R1 CHOICE","Q2")]):
    a=routes["package_paths"][data]
    y=213+i*107
    line(328,y-15,R,y-15)
    txt(328,y,k,9,"t")
    txt(328,y+31,f"{a['mean_direct_mm']:.2f} mm",23,"b")
    txt(328,y+52,"Mean straight-line distance",10,"r")
    txt(328,y+68,f"Longest projection   {a['max_direct_mm']:.2f} mm",9.6,"r")
para(328,426,"The drawing joins port centres to the outer lane positions. Actual substrate routes remain open.",R-328,10.05,13,limit=475)
head(511,"On the carrier")
para(L,540,"J2 carries 32 data pairs plus a clock pair. All use the top surface without signal vias. The TX copper is 51.60 mm per leg plus a 0.56 mm coupling gap. RX copper is 51.92 mm. Drawn P and N lengths agree within each pair. The two peer interfaces add another 16 pairs.",limit=597)
para(L,620,"A projection of 45,324 track samples onto the filled ground layer found no missing reference points. It checks geometric coverage. Return-current density, transitions, crosstalk, clock jitter and actual loss need extraction and measurements.",limit=668)
note(692,"Do not count the package twice","The 51.75 mm board-span sensitivity leaves only 0.61 dB with illustrative package and PCB losses. A 1.5 dB/in board assumption misses by 0.41 dB. The package distances above stop at U1. They are separate from the carrier.",81)
end("Signal evidence   /   board/paths.csv   /   board/routing.json   /   Sources 04-05")

start(7,"Power   /   Distribution and thermal budget","Where the 1,250 W budget goes",
      "The rack scenario reserves 30 kW of 120 kW for shared equipment. That leaves 90 kW for 72 devices. Each row changes assumptions. No physical input power was measured.")
table(196,[158,77,74,95,105],[["Scenario","Core W","Gb/s/pin","Input W","Margin W"]]+[
   [title,str(a["core_W"]),str(a["speed_Gbps"]),f"{a['entry_W']:,.2f}",f"{a['margin_W']:+,.2f}"]
   for key,title in zip(("reduced","study","stretch","loss_corner","energy_corner","compute_corner"),
       ("Reduced activity","12.8 at 75% activity","14 at full activity","Lower efficiencies","2 pJ/bit at full activity","Higher compute load"))
   for a in [cases[key]]],h=22.2,emph=(2,3))
para(L,379,"The 12.8 Gb/s case uses a published PHY example. The 14 Gb/s case needs a faster qualified interface. At the nominal conversion efficiencies, 25 of 72 combinations exceed the allocation. The sample grid carries no probability weights.",limit=438)
head(466,"Full activity at 14 Gb/s and 1 pJ per transferred bit")
for i,(label,vv) in enumerate([("Compute, memory and I/O",1047.064),("Rear converters",118.714739),("Other loads and losses",69.773076)]):
    y=498+i*27
    txt(L,y,label,10,"m")
    rect(206,y-9,255*vv/1047.064,10,.12+.17*i)
    txt(R,y,f"{vv:,.2f} W",9.5,"t",align="right")
para(L,587,"The package alone approaches 1.05 kW. Another 188.49 W must leave the rear converter bank, front-end converters and the rest of the board. The 14.45 W margin at the input is too small to absorb the modeled loss corner.",limit=649)
note(677,"Power entry is a design constraint","At 48 V, 1,250 W implies 26.04 A at the connector. The auxiliary branch sits before U2. Its independent protection, fault isolation, sequencing, temperature rise and shutdown behavior need validation. The board must remain unpowered.",95)
end("Power calculations   /   engineering/screen.json   /   Sources 02-03, 06-08")

start(8,"Assembly   /   Mechanical interfaces","Power directly under the processor",
      "The rear layout places sixteen conversion blocks under U1. Each block lines up with 169 power and return contacts. Conductors would need filled, capped and qualified via-in-pad construction.")
for i,(name,wide,height,shade,lab) in enumerate([
    ("Upper cold plate",108,35,.76,"108 × 108 mm"),
    ("HBM and compute",70,23,.18,"4 dies + 12 stacks"),
    ("Interconnect and substrate",100,22,.86,"100 × 100 mm"),
    ("Carrier",180,20,.48,"3.2 mm board"),
    ("Rear supply blocks",89,29,.16,"16 blocks"),
    ("Rear cold plate",96,26,.76,"96 × 96 mm")]):
    y=[192,232,260,288,315,351][i]
    a=177-wide*.705
    if i==4:
        for j in range(4):
            rect(a+wide*1.41*j/4,y,wide*1.41/4-2,height,shade,.1)
    else:
        rect(a,y,wide*1.41,height,shade,.1)
    line(177+wide*.705+3,y+height/2,326,y+height/2,.45,.48)
    txt(335,y+height/2,name,10,"s")
    txt(335,y+height/2+11,lab,8.5,"t")
txt(L,405,"SECTION   /   VERTICAL DIMENSIONS EXAGGERATED",8.5,"t")
head(445,"What the STEP model establishes")
para(L,474,"The proposed envelope measures 180 × 240 × 29.1 mm, excluding fittings and hardware. Reimport verified 385 named solids, eight mounting holes and 414 nominal contacts. The test found no positive-volume overlaps across 73,920 pairs.",limit=532)
para(L,560,"Adding 0.20 mm to every component edge exposed 24 pairs of series capacitors and 10 resistor pairs in conflict. Revised spacing leaves a nominal minimum of 0.50 mm. The same test now finds zero conflicts. A 10 mm rear cavity still falls short by 2.4 mm.",limit=626)
note(656,"A mechanical fit cannot establish current capacity","At 600 W and 0.75 V the core draws 800 A. With 25% imbalance a core contact would carry about 1.20 A. A hypothetical 1 A limit would require 187 output and return sites per block. Only 169 are allocated. Thermal and electrical qualification may require a new contact map.",115)
end("Assembly   /   mechanical/M12-integrated.step   /   mechanical/assembly.json")


start(9,"Verification   /   What can be reproduced","Release evidence and decision gates",
      "KiCad checks the internal component and connection model. Every symbol uses passive terminals. The software cannot detect two physical output drivers fighting each other in this representation.")
head(190,"Electrical design checks")
table(209,[281,228],[
    ["Checked item","Result"],
    ["KiCad version and schematic hierarchy","10.0.8   /   37 sheets"],
    ["References and symbol units","331   /   382"],
    ["Contact assignments across three views","7,335 matched"],
    ["Nets and tracks","180   /   921"],
    ["Through vias and filled copper zones","4,420   /   22"],
    ["Electrical rule violations","0"],
    ["Layout rule violations and unconnected items","0   /   0"],
    ["Schematic-to-board mismatches","0"]],h=21.7)
para(L,431,"The audit compares each contact in the source model, KiCad XML and native board. It reads back the routed copper and checks all 49 serial pairs. No PCB check category is ignored in the saved report. The schematic checker omits SPICE model checks.",limit=490)
head(514,"Three decisions before fabrication")
for i,(k,t) in enumerate([
    ("01   /   DIE","Obtain an N2 process design kit and legal SRAM, HBM and link macros. Implement the full compute and control logic. Close routed timing and power integrity for one complete quadrant."),
    ("02   /   PACKAGE","Obtain the bump and ball maps and a packaging supplier review. Extract the HBM and PCIe channels. Verify warpage, die test, yield, power delivery and cooling on both faces."),
    ("03   /   BOARD","Replace the abstract parts. Check protection, signal integrity, rail transients and mechanics against vendor data. Rebuild the design and repeat all checks before a fabrication decision.")]):
    y=545+i*65
    txt(L,y,k,9.1,"t")
    para(L+104,y,t,D-104,10,13.4,limit=y+44)
line(L,735,R,735)
para(L,755,"The present evidence supports design review. It does not establish MLPerf performance, savings against a commercial GPU, or readiness for procurement.",size=9.9,lead=13,limit=778)
end("Saved checks   /   board/erc.json   /   board/drc.json   /   board/netlist.xml")

start(10,"Sources   /   Electrical appendix","Sources and reproduction",
      "The references below document external technology and examples. Dimensions, signal assignments, activity, power and placement in this project remain engineering assumptions.")
links=[
    ("TSMC   /   High-density 2 nm SRAM macro","https://research.tsmc.com/page/memory/4.html"),
    ("Samsung   /   48 GB HBM4E sample","https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples"),
    ("Cadence   /   HBM4E PHY example","https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html"),
    ("PCI-SIG   /   PCI Express 6.0 signaling","https://pcisig.com/pci-express-6.0-specification"),
    ("PCI-SIG   /   Example loss budget, slides 15 to 17","https://pcisig.com/sites/default/files/files/PCI-SIG%20Cabling%20Webinar_FINAL.pdf#page=15"),
    ("Vicor   /   Lateral and vertical power delivery","https://www.vicorpower.com/resource-library/white-papers/boosting-performance-in-48v-power-distribution"),
    ("NBS   /   Copper wire tables","https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31.pdf"),
    ("Texas Instruments   /   Reference converter dimensions","https://www.ti.com/tool/TIDA-050095"),
    ("TSMC   /   N2 technology and process status","https://www.tsmc.com/english/dedicatedFoundry/technology/logic/l_2nm"),
]
for i,(label,url) in enumerate(links):
    y=199+27*i
    txt(L,y,f"{i+1:02d}",9,"t")
    txt(L+32,y,label,10.45,"m",limit=377)
    txt(R,y,"Open source",8.6,"t",align="right")
    line(R-57,y+2,R,y+2,.5)
    line(L,y+9,R,y+9,.35,.72)
    c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
head(469,"Reproduce the checks from the extracted M12 folder")
para(L,499,"The first command needs Python 3.11 or later. The second also needs Icarus Verilog, Yosys, KiCad CLI and the Open CASCADE bindings described in the README. Run these commands on a clean copy.",limit=546)
rect(L,560,D,58,.93)
txt(L+15,582,"python -B audit.py",10,"t")
txt(L+15,602,"python -B audit.py --synth --cad --step",10,"t")
note(652,"Appendix   /   37 original vector sheets from the KiCad project",
     "The next sheet is the electrical index. Individual sheets show numbered contact groups, power conversion blocks, control functions, host interfaces and passives. For board coordinates, use Explore-M12.html or open board/kicad/M12.kicad_pro. This release intentionally omits production CAM files.",114)
end("End of review   /   Electrical appendix follows   /   R1 is not approved for fabrication")
c.save()


def merge(sheets):
    first=PdfReader(pdf_buffer)
    other=PdfReader(sheets)
    assert len(first.pages)==10 and len(other.pages)==37
    w=PdfWriter()
    w.append(first)
    w.append(other,outline_item="M12 electrical appendix / 37 sheets",import_outline=False)
    w.add_metadata({"/Title":"X288 M12 / Carrier R1 and compute package",
                    "/Author":"Ardoise X288","/Subject":"Engineering review. Do not fabricate or power."})
    with PDF.open("wb") as stream:
        w.write(stream)
    print(PDF.name,len(w.pages),PDF.stat().st_size)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sheets",type=Path,help="Use a black-and-white export from the matching KiCad project.")
    args=p.parse_args()
    if args.sheets:
        merge(args.sheets)
    else:
        import shutil
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)
            shutil.copytree(ROOT/"board/kicad",folder/"model")
            dest=folder/"sheets.pdf"
            subprocess.run(["kicad-cli","sch","export","pdf","--black-and-white","--exclude-drawing-sheet",
                            "--output",dest,"M12.kicad_sch"],cwd=folder/"model",check=True)
            merge(dest)

