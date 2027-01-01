"""Build the monochrome M12 R2 design review with ReportLab 4.4.10."""
from pathlib import Path
import math, json, csv
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics as fm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A4
from io import BytesIO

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
    fm.registerFont(TTFont(alias, str(ROOT / "fonts" / ("IBMPlex" + file + ".ttf"))))
W, H = A4
L, R = 43, W - 43
D = R - L
PDF = ROOT / "X288-M12-R2-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R2 compute die and memory interfaces")
c.setSubject("GT2N research implementation and interface engineering")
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
    txt(R, 37, "M12   /   R2       01 JAN 2027", 8, "t", 0.15, "right")
    line(L, 49, R, 49, 1.3, 0)
    txt(L, 74, f"{n:02d}   /   " + area.upper(), 8.7, "t")
    txt(L, 110, title, sz, "b", limit=D)
    para(L, 134, sub, size=11.2, lead=15.4, font="m", limit=167)


def end(note):
    line(L, 793, R, 793, 0.8, 0)
    txt(L, 811, note, 7.65, "t", limit=433)
    txt(R, 811, f"{num:02d}   /   14", 8.2, "t", align="right")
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



die = read("die/results.json")
plan = read("plan/results.json")
ports = read("escape/results.json")
physical = read("physical/results.json")
small, whole = physical["lane"], physical["chiplet"]
den = read("physical/density.json")
mesh = read("noc/results.json")
zones = [p for p in rows("die/floorplan.csv") if p["die"] == "Q2"]
rev = "https://github.com/LuxuriantTech/X288/tree/m12-r2/hardware/m12-r2/"


def panel(y, label, content, h=78):
    rect(L,y,D,h,.945)
    rect(L,y,2.4,h,.12)
    txt(L+13,y+20,label,10,"b",limit=D-26)
    para(L+13,y+38,content,D-26,size=9.85,lead=13.3,limit=y+h-7)


def metric(x,y,title,value,detail,width=156):
    line(x,y,x+width,y,1.1,0)
    txt(x,y+17,title.upper(),8.2,"t",.25,limit=width)
    txt(x,y+47,value,21,"b",limit=width)
    txt(x,y+63,detail,8.5,"m",.3,limit=width)


def package(x,y,a):
    scale=a/74
    for z in rows("die/package.csv"):
        k=z["kind"]
        if k=="substrate":
            continue
        u=x+(37+float(z["x_min"]))*scale
        v=y+(35-float(z["y_max"]))*scale
        w=float(z["width"])*scale
        h=float(z["depth"])*scale
        rect(u,v,w,h,{"logic":.12,"memory":.9,"interposer":.985}[k],0,.55)
        if k=="logic":
            txt(u+w/2,v+h*.44,z["ref"],12,"b",1,"mid")
            txt(u+w/2,v+h*.65,"64 TILES",7,"t",.9,"mid")
        if k=="memory":
            txt(u+w/2,v+h*.56,z["ref"],8.7,"t",.08,"mid")


def layout(x,y,w):
    r=w/22
    rect(x,y,w,r*20,.97,0,.8)
    colors={"HBM":.06,"controller":.24,"link":.18,"adapter":.38,"host":.16,
            "tensor":.58,"vector":.8,"accum":.22,"RF":.27,"L2":.42,"routing":.99,"NoC_PDN":.88,
            "margin":1,"control":.735,"feed":.62}
    for p in zones:
        u=x+r*float(p["x"])
        v=y+r*(20-float(p["y"])-float(p["h"]))
        a=r*float(p["w"])
        b=r*float(p["h"])
        rect(u,v,a,b,colors.get(p["kind"],.68),.96,.14)
        k=p["name"]
        if k in ["H0","H1","H2","DX","DY","HOST","CMD","DMA","PTW","PLL","DFT","BOOT"]:
            txt(u+a/2,v+b/2+2.25,k,7.2 if len(k)<4 else 6.2,"b",1 if colors.get(p["kind"],.68)<.5 else .08,"mid")
    for p in rows("die/tiles.csv"):
        if p["die"]=="Q2":
            u=x+float(p["x_mm"])*r
            v=y+(20-float(p["y_mm"]))*r
            rect(u-r*.915,v-r*.79,r*1.83,r*1.58,None,.05,.22)


def link(y,title,path,detail=""):
    txt(L,y,title,10,"s",limit=332)
    txt(R,y,"OPEN  /  "+detail,8.2,"t",.28,"right",limit=168)
    line(L,y+7,R,y+7,.4,.7)
    c.linkURL(path,(L,H-y-5,R,H-y+11),relative=0,thickness=0)


start(1,"Engineering decision","X288 M12 R2",
      "A wider compute die gives the HBM interfaces room to grow. A first pass through a 2 nm research library exposes the timing problem that still blocks the digital design.",30)
package(L,185,304)
x=L+327
txt(x,203,"COMPUTE PACKAGE",9,"t")
for i,(v,s) in enumerate([("576 GB","12 local HBM4E targets"),("22 × 20 mm","Each compute die"),("2.0 mm","Shared edge reserve"),("100 × 100 mm","Unchanged outer package")]):
    yy=226+i*65
    txt(x,yy+13,v,18.3,"b")
    txt(x,yy+30,s,9.5,"m",.25)
    line(x,yy+43,R,yy+43,.45,.65)
txt(L,492,"Interposer plan at 74 × 70 mm. Q2 owns the host interface.",8.4,"m",.25)
head(525,"What the evidence supports")
table(548,[123,296,90],[
    ["Scope","Strongest check","Decision"],
    ["Physical outline","64 tiles per die and twelve stack positions","Fits the model"],
    ["HBM wiring","30,720 proposed planar routes","Conditional"],
    ["BF16 feedback","Four independent sums meet the 1 ns target","One corner"],
    ["64 INT8 engines","1 ns fails. The 3.5 ns route has 6,638 violations","Revise"],
    ["Full GPU","Hard IP, power grid and sign-off are missing","On hold"]],21.5,emph=(4,),left=(0,1),size=9.25)
panel(697,"Release status",
      "Use R2 for design review and reproducible experiments only. Do not manufacture, connect or energize the carrier. No X288 chip has been built or benchmarked.",71)
end("DESIGN REVIEW    /    RESEARCH HARDWARE    /    01 JAN 2027")


start(2,"Package geometry","Two millimetres for HBM",
      "The 9 mm PHY footprints, seal width, corner allowance and minimum separation are unchanged. Extra die width provides the clearance.")
for j,(version,w,centers,remark) in enumerate([("R1",20,(5.2,14.8),"No spare width"),("R2",22,(5.5,16.5),"2.00 mm to allocate")]):
    y=195+j*94
    u=L+43
    k=20.7
    txt(L,y+22,version,12,"b")
    rect(u,y,w*k,38,.96,.2,.6)
    for z in [0,w-.7]:
        rect(u+z*k,y,.7*k,38,.71)
    for idx,at in enumerate(centers):
        a=u+(at-4.5)*k
        rect(a,y,9*k,38,.1)
        txt(a+4.5*k,y+23,f"H{1-idx}    /    9.0 mm",10,"s",1,"mid")
    txt(u,y+54,f"{w} mm die edge",8.7,"t")
    txt(u+w*k,y+54,remark,8.7,"t",.1,"right")
txt(L,363,"Each gray end reserves 0.30 mm for the seal and 0.40 mm at the corner.",9.1,"m",.23)
head(395,"How much can each interface grow?")
table(418,[202,116,100,91],[
    ["Limit","Current width","With fixed sites","Recentered"],
    ["Two interfaces sharing the edge","9.00 mm","9.60 mm","10.00 mm"],
    ["Side interface beside boot and host","9.00 mm","9.40 mm","9.70 mm"],
    ["Common limit across all three","9.00 mm","9.40 mm","9.70 mm"]],25,emph=(3,),size=9.45)
para(L,542,"The new pair has a 2.00 mm physical gap. Retaining a 0.60 mm separation frees 1.40 mm. Another 0.30 mm at each outer end brings the shared reserve to 2.00 mm. With fixed centers the outer ends limit growth.")
para(L,610,"Moving H2 by 0.15 mm toward the host balances its clearance to boot and host logic. If the supplier requires 0.20 mm at each end, the common width limit falls to 9.00 mm at fixed centers and 9.30 mm after recentering. Any move requires a new pin map.")
panel(689,"Cost of the geometry change",
      "Four dies add 160 mm² of logic footprint (+10%). Interposer area grows from 4,900 to 5,180 mm² (+5.71%). Yield, test cost and purchase price remain unknown.",79)
end("INPUTS    /    die/revision.json    /    die/alternatives.csv    /    die/interfaces.csv")


start(3,"Compute die","Sixty-four tiles in one outline",
      "Q2 carries the host connection and the same three memory interfaces as its peers. All reservations use the local 22 × 20 mm coordinate system.")
layout(L,181,345)
x=L+362
for i,(a,b) in enumerate([("8 × 8","Compute tiles"),("12,160","SRAM bank envelopes"),("63 MiB","SRAM payload"),("256 KiB","Extra accumulator state"),("1,170","Placed regions")]):
    yy=190+60*i
    line(x,yy,R,yy,.6,.35)
    txt(x,yy+24,a,17.5,"b")
    txt(x,yy+41,b,9.2,"m",.2)
txt(L,513,"Q2 as placed. Dark regions include memory PHYs, die links and host I/O.",8.6,"m",.25)
head(543,"One tile after charging the extra state")
table(564,[235,137,137],[
    ["Area budget","R1 with R2 state","R2"],
    ["Gross tile","2.4964 mm²","2.8914 mm²"],
    ["SRAM reservations","0.6538 mm²","0.6538 mm²"],
    ["Logic at 65% placement utilization","1.8952 mm²","1.8952 mm²"],
    ["Remaining area","-0.0527 mm²","+0.3423 mm²"]],21,emph=(4,))
para(L,695,"Each tile adds 4 KiB for alternating FP32 accumulators and 0.04 mm² of feed logic before placement loss. The estimate uses hypothetical macro densities. Only 111 of 324 tile cases pass the sensitivity grid. These counts do not estimate manufacturing yield.",size=10.4)
end("COORDINATES    /    die/floorplan.csv    /    die/tiles.csv    /    die/banks.csv")


start(4,"HBM4E interface","A route to every proposed stack",
      "The four chiplets serve three stacks each. The new landing map uses four signal layers in a planar interposer experiment.")
package(L,186,242)
x=L+266
txt(x,200,"ONE H1 LANDING FIELD",8.5,"t")
rect(x,224,237,80,.97,0)
rect(x+53,230,178,68,.79,.05,.6)
for i in range(18):
    line(x+61+i*9.5,237,x+61+i*9.5,291,.65,.38)
txt(x,322,"12 mm stack envelope",9,"s")
txt(x+236,322,"0.31 mm rim",8.8,"t",.1,"right")
line(x+231,302,x+231,310)
line(x+237,302,x+237,310)
para(x,348,"Shifting the assignment from 15 to 18 columns increases the tightest H1 rim from 175 to 310 µm. Two unused outer columns remain.",w=236,size=10,lead=14)
txt(L,434,"Top view and lateral landing position. Vertical detail is enlarged.",8.4,"m",.3)
head(462,"Each PHY carries 2,048 data lines and 512 trial support signals")
table(483,[222,134,153],[
    ["Route census","One stack","Whole module"],
    ["Signals","2,560","30,720"],
    ["Planar segments","7,680","92,160"],
    ["Tracks on each of four layers","640","7,680"],
    ["Sites on both ends","16,000","192,000"]],22)
para(L,619,"The new assignment places 160 active columns per stack with four tracks per column per layer. Reusing the pattern on three layers leaves 640 signals per stack without tracks. The simpler three-layer count in the die model tests aggregate capacity only.",size=10.25)
panel(688,"Electrical qualification remains open",
      "Planar paths span 8.089 to 8.283 mm before vertical transitions. The 194 µm spread gives no data eye, skew or insertion-loss result. The pin map and via dimensions are provisional.",80)
end("ROUTING MODEL    /    escape/escape.py    /    escape/stacks.csv    /    escape/results.json")


start(5,"Network topology","Twelve ways into the mesh",
      "Each stack splits its 32 channels over four edge routers. The same 64 cores receive the same input traffic in both scheduling trials.")
x0,y0,step=L+33,204,29.3
for i in range(8):
    line(x0+i*step,y0,x0+i*step,y0+7*step,1,.62)
    line(x0,y0+i*step,x0+7*step,y0+i*step,1,.62)
for k,(i,j) in mesh["model"]["endpoint_sites"]["striped"].items():
    x,y=x0+step*i,y0+step*(7-j)
    if k.startswith("C"):
        rect(x-9,y-7,18,14,.91,.2,.4)
        txt(x,y+2,k,6.45,"t",0,"mid")
    elif k.startswith("H") and k!="HOST" and int(k.split(".")[1])%8==0:
        if k.startswith("H2"):
            line(x-21,y,x-9,y,2,0)
        else:
            line(x,y+7,x,y+18,2,0)
for k,x,y in [("H2",L+5,249),("H1",x0+step*1.5,442),("H0",x0+step*5.5,442),
              ("DY",x0+3*step,186),("DX",x0+7*step+19,y0+4*step+2),("HOST",L+5,y0+6*step+2)]:
    txt(x,y,k,7.8,"b",0,"mid")
x=L+277
txt(x,196,"Q2   /   NETWORK RESERVATIONS",8.6,"t")
for i,(a,b) in enumerate([("112","bidirectional neighbor links"),("15","external link windows"),
                         ("1,088","trial wires per link, both ways"),("2.33 mm","longest unbuffered span")]):
    base=227+i*39
    txt(x,base,a,12.4,"b")
    txt(x+62,base,b,9.3,"m",limit=172)
    line(x,base+8,R,base+8,.45,.69)
para(x,391,"The GDS plan also sets aside 126 clock branches. Each path measures 13.695 mm before the local clock tree. Equal length cannot establish clock skew.",w=229,size=9.35,lead=13.2)
head(477,"Completion time on the same synthetic traces")
data=[["Payload","Bytes","One tap","Four taps","Fewer ticks"]]
for k,n,b in [("read_calibration","Balanced reads","393,216"),("inference","Inference","197,376"),("full_training","Training traffic","405,888")]:
    case=mesh["workloads"][k]
    a,b2=(case[j]["cycles"] for j in ("concentrated","striped"))
    data.append([n,b,fmt(a),fmt(b2),f"{(a-b2)/a:.2%}"])
table(499,[145,84,86,88,106],data,24)
para(L,622,"The busiest balanced-read edge carries 1,792 lines with one tap and 1,024 with four. The improvement does not hold for every phase. Gradient exchange alone rises from 700 to 707 ticks.",size=10.3)
panel(689,"Keep modeled bandwidth separate from measured performance",
      "The 64-byte flits move at most one hop per tick in this experiment. Frequency, router delay and the full switch fabric remain unvalidated. No model was trained on X288 silicon.",79)
end("NETWORK    /    plan/M12-Q2-plan.gds    /    noc/results.json    /    plan/links.csv")


start(6,"Functional verification","Two executable datapaths",
      "The first design exercises dispatch and memory arbitration across all 64 engine IDs. A second design tests a single floating-point lane independently.")
for j,t in enumerate(["Command","64 engines","3 arbiters","3 memory models"]):
    x=L+j*131
    rect(x,190,115,41,.93 if j!=1 else .12,0,.4)
    txt(x+57.5,214,t,10.15,"s",1 if j==1 else 0,"mid")
    if j<3:
        line(x+115,210,x+131,210,1)
        line(x+126,207,x+131,210,1)
        line(x+126,213,x+131,210,1)
line(L+57,231,L+57,247)
line(L+57,247,L+450,247)
line(L+450,247,L+450,231)
rect(L+144,240,222,14,1)
txt(L+255,250,"RESPONSE, STATUS AND PARITY",8.35,"t",0,"mid")
head(286,"INT8 vehicle   /   144 billion local bytes per chiplet")
table(306,[159,82,82,80,106],[
    ["Directed case","Reads","Stores","Cycles","MACs"],
    ["Ideal service","512","64","397","2,048"],
    ["Stalled service","512","64","817","2,048"],
    ["Final legal frame","1,984","64","2,656","7,936"]],24)
para(L,428,"Twelve cases cover reset, backpressure, end-of-memory access, invalid commands and injected faults. All pass after logic mapping and on the clock-tree netlist. The routed Verilog matches that netlist byte for byte. Memory responses come from the testbench.")
head(505,"BF16 × BF16 with FP32 accumulation")
metric(L,528,"Exact comparisons","45,736","Output bits and flags")
metric(L+177,528,"Pipeline","4 stages","One independent input per tick")
metric(L+354,528,"Negative controls","6 rejected","Three per test vehicle",155)
para(L,619,"The lane supports normal and zero inputs, rounds once to nearest even and explicitly flags exceptions. Subnormal inputs are unsupported. Tiny nonzero results before rounding are flushed. Three pending inputs were discarded by reset.",size=10.3)
panel(688,"What a passing gate simulation establishes",
      "The same vectors reproduce the expected outputs using cell functions derived from Liberty. No propagation delays are annotated. The separate timing analysis can fail even when these tests pass.",80)
end("LOGIC    /    rtl/results.json    /    rtl/bf16/results.json    /    physical/*/gates.txt")


def density(key,x,y,size):
    g=den[key+"_occupancy"]
    high=max(map(max,g))
    step=size/64
    for j,row in enumerate(g):
        for i,k in enumerate(row):
            if k:
                rect(x+step*i,y+step*(63-j),step+.08,step+.08,1-.94*(k/high)**.7)
    rect(x,y,size,size,None,0,.65)


start(7,"Academic 2 nm implementation","What was actually routed",
      "OpenROAD placed standard cells and routed their signal nets with GT2N. Each map shows cell origins in 64 × 64 bins. The two drawings have different physical scales.")
for i,(key,k,label) in enumerate([("lane",small,"BF16 lane"),("chiplet",whole,"64-engine INT8 vehicle")]):
    x=L+i*267
    density(key,x,180,242)
    txt(x,441,label,10.4,"s")
    p=k["placement"]
    txt(x+242,441,f'{p["width_um"]:.3f} µm',8.5,"t",.13,"right")
txt(L,464,"Darker bins contain more cells. Each map uses its own maximum.",8.9,"m",.3)
table(485,[224,134,151],[
    ["Route audit","BF16 lane","INT8 vehicle"],
    ["Cells after logic mapping",fmt(small["mapped_cells"]),fmt(whole["mapped_cells"])],
    ["Cells after physical optimization",fmt(small["placement"]["components"]),fmt(whole["placement"]["components"])],
    ["Register count","206","7,536"],
    ["Signal nets with route geometry","3,046","140,262"],
    ["Signal wire length","3.543 mm","362.971 mm"],
    ["Vias","16,359","952,432"],
    ["Final supported router violations","0","0"]],22.2,emph=(2,))
panel(689,"The 119 µm test layout does not contain a complete 22 mm GPU die",
      "The larger vehicle implements one INT8 MAC per engine and three abstract ports. It omits production SRAM, HBM PHYs, a full SIMD datapath and the power grid. GT2N is an academic kit.",79)
end("CELL ORIGINS    /    physical/density.json    /    physical/*/routed.def.gz")


start(8,"Compute density","Can the lane outlines fit?",
      "The routed BF16 experiment supplies an actual width and height for this packing test. The complete Q2 drawing contains 128 matrix regions, two in every core.")
g=plan["lane_test"]
assert g["outline_count"]==131072 and g["outline_nm"]==[18858,18864]
assert g["pitch_nm"]==[21000,20736] and g["shape"]==[64,16]
head(191,"One matrix region at the planned density")
a=D/1416.194
rect(L,217,D,333.722*a,.95,.1,.75)
for j in range(16):
    for i in range(64):
        x=L+((1416.194-63*21-18.858)/2+i*21)*a
        y=217+((333.722-15*20.736-18.864)/2+j*20.736)*a
        rect(x,y,18.858*a,18.864*a,.25 if (i//4+j//4)%2==0 else .50)
txt(L,355,"64 columns × 16 rows per region. Shading separates groups of four.",8.9,"m",.3)
txt(R,355,"1,416.194 × 333.722 µm",8.7,"t",.15,"right")
table(378,[226,137,146],[
    ["Packing check","Horizontal","Vertical"],
    ["Routed lane extent","18.858 µm","18.864 µm"],
    ["Placement pitch","21.000 µm","20.736 µm"],
    ["Gap between neighbors","2.142 µm","1.872 µm"],
    ["Clearance per side at mid-gap","1.071 µm","0.936 µm"]],23,emph=(4,))
head(525,"A small change removes the margin")
para(L,559,"This arrangement fits 1,024 outlines per region, or 131,072 across Q2. They cover 46.63 mm² before interconnect. The drawing reserves 0.936 µm per side for each outline. This clearance is a design assumption.",size=10.4)
para(L,627,"If each side needs 1 µm, the same region can fit just 67 columns by 15 rows on an aligned rectangular grid, even before snapping to placement sites. That leaves 1,005 positions, 19 short of the target.",size=10.4)
panel(696,"A placement test only",
      "Layer 152 repeats the boundary of the test circuit. Each pipe still needs operand distribution, a reduction network, feedback, power, clocks and a legal pin map.",76)
end("PACKING    /    plan/plan.py    /    plan/M12-Q2-plan.gds    /    physical/lane")


start(9,"Accumulation","Keeping a four-stage lane busy",
      "Each update needs the previous FP32 sum. A stream can return every fourth cycle. Rotating between four independent sums fills the other three cycles.")
fb=physical["feedback"]
assert fb["placement"]["components"]==3835 and g["alternative_nm"]==[18942,18864]
head(193,"Issue slots with two and four independent sums")
for j in range(12):
    xx=L+104+j*33.6
    txt(xx+15,225,str(j+1),8.35,"t",.25,"mid")
    for row in (0,1):
        active=row==1 or j%4<2
        y=234+row*34
        color=[.1,.35,.64,.85][j%4] if active else .96
        rect(xx,y,30,27,color,.6,.35)
        txt(xx+15,y+17,"ABCD"[j%4] if active else "-",10.3,"b",
            1 if color<.5 else .1,"mid")
txt(L,251,"Two streams",10,"s")
txt(L,285,"Four streams",10,"s")
para(L,320,"Over 1,024 offered cycles, two streams issue 512 updates. Four issue 1,024. The testbench checks 6,656 retiring sums, stream IDs and flags, including random hazards. Injecting a fault in the forwarding path causes the expected failure.",size=10.4)
head(393,"Same arithmetic, different physical implementation")
table(414,[167,68,113,80,81],[
    ["Hold repair","Cells","Area in µm²","Setup","Hold"],
    ["One pass, 10 ps","3,847","492.71","+42.012 ps","-5.006 ps"],
    ["One pass, 20 ps","4,239","492.71","+36.212 ps","-6.366 ps"],
    ["Two passes","3,898","492.71","+35.640 ps","+3.626 ps"],
    ["Two passes, compact","3,835",f'{18.942*18.864:.2f}',"+42.175 ps","+5.352 ps"]],24,emph=(4,),size=9.3)
para(L,561,"Raising the initial utilization target from 35% to 45% and reducing the core border from 1.5 to 1 µm cuts the outline area by 27.48%. Layer 153 substitutes this compact layout for the isolated lane on layer 152. Both geometries fit individually.",size=10.25)
para(L,627,"The compact circuit meets a 1 ns constraint in the nominal model. Applying ±5% cell delay factors leaves +2.026 ps setup and +3.333 ps hold. The simulation assumes an always-ready output.",size=10.25)
panel(696,"Four streams require independent work",
      "Replicating four private FP32 sums per slot uses 32 KiB per core. The original shared plan allocates 4 KiB. Splitting a single sum can also change rounding. Both issues remain open.",76)
end("FEEDBACK    /    rtl/feedback/trial.py    /    physical/feedback/stress.txt")


start(10,"Timing closure","Why 64 engines miss the 1 ns target",
      "Positive slack means the signal met its modeled deadline. Negative setup slack indicates late data. Negative hold slack means a signal can change too soon.")
head(194,"Timing by design, with the original constraints")
table(215,[192,101,110,106],[
    ["Global-route RC estimate","Setup","Hold","Result"],
    ["BF16 lane","+37.36 ps","+1.81 ps","Pass at TT"],
    ["64 INT8 engines","-2,196.15 ps","-213.05 ps","Fail"]],27,emph=(2,))
para(L,323,"Both runs use GT2N W31 low-threshold cells at the nominal 0.7 V, 25 °C corner. The clock period is 1,000 ps with 45 ps setup and 15 ps hold uncertainty. Parasitics are estimated from global routing. The next page compares them with timing after detailed routing.",size=10.25)
head(398,"A second read of the 64-engine timing database")
table(419,[193,105,100,111],[
    ["Path class","Setup","Hold","Bottleneck"],
    ["Register to register","-1,889.561 ps","-20.404 ps","Internal logic"],
    ["Input to register","-650.593 ps","-213.048 ps","Response data"],
    ["Register to output","-2,196.153 ps","+257.497 ps","Request parity"],
    ["Input to output","+78.273 ps","+113.271 ps","None at TT"]],24.5,size=9.45)
para(L,569,"The analysis counts 7,713 failing setup paths and 3,460 failing hold paths, capped at one per endpoint per check. The worst setup endpoint is req_parity[0]. The worst hold path starts at response input rsp_rdata[189].",size=10.3)
para(L,636,"The next RTL change should register the winning request before address and parity generation. Measure the extra service cycle against queue throughput. Recheck all three memory groups.",size=10.3)
panel(697,"A router result cannot settle the timing question",
      "The router skipped unsupported enclosure rules on V1 through V8. Neither zero reported violations nor a passing functional simulation establishes manufacturing compliance.",71)
end("TIMING    /    physical/chiplet/classes.txt    /    paths.rpt    /    constraints.sdc")



start(11,"Physical experiment","What changes at a slower clock?",
      "The 64-engine trial keeps the same arithmetic, register count and three memory groups. Only the clock period and the physical implementation change.")
head(190,"The first hold correction increases congestion")
table(209,[194,118,94,103],[
    ["Trial at 3.5 ns","New hold buffers","Overflow","Hold slack"],
    ["Direct repair","24,825","411","No route"],
    ["Placement redistribution","Same cells","155","No route"],
    ["198 input buffers first","12,455","0","-20.40 ps"],
    ["Incremental repair","+40","0","+5.08 ps"]],24,emph=(4,),size=9.35)
para(L,354,"The direct repair used a 25 ps hold margin and exhausted local routing capacity. The revised pass buffers the inputs and targets 10 ps, then requests 5 ps on the global-route estimate. Both buffer placement and the repair target changed.",size=10.4)
para(L,417,"A 3.5 ns period corresponds to a nominal 285.7 MHz. Both trials keep the same external input and output delays and clock uncertainty. The lower frequency gives late data more time. The added buffers address early changes.",size=10.4)
head(492,"After detailed routing and RC extraction")
def fmt_slack(v):
    return f"{v:+,.3f} ps"
comparison=[["Test circuit","Period","Setup","Hold","Failing paths*"]]
for label,key in [("BF16 lane","lane"),("INT8 initial","chiplet"),("INT8 revised","corrected")]:
    if key in physical:
        item=physical[key]
        rc=item["extracted"]
        comparison.append([label,fmt(item["period_ps"])+" ps",fmt_slack(rc["setup_ps"]),fmt_slack(rc["hold_ps"]),
                           f'{rc["failing_setup"]:,} / {rc["failing_hold"]:,}'])
    else:
        raise ValueError("Missing extraction results")
table(510,[118,77,104,101,109],comparison,24,emph=(3,),size=9.3)
txt(L,623,"* Setup / hold, each limited to one violating path per endpoint.",8.65,"m",.3)
para(L,651,"The revised layout still has 6,638 violations after detailed routing. Zero global overflow does not guarantee legal wires. Read the extracted timing as a diagnostic only. The 3.5 ns layout fails review.",size=10.05)
panel(708,"BF16 sensitivity",
      "The lane's hold slack falls to -0.937 ps when early cell delays decrease by 3% and late delays increase by 3%. This sensitivity test cannot replace process characterization.",66)
end("IMPLEMENTATION    /    physical/iterations.txt    /    physical/*/extraction.txt")


start(12,"Routing diagnosis","Where the 3.5 ns layout fails",
      "The 6,638 routing markers cluster near the top edge of the reduced INT8 circuit. The rectangle containing all markers occupies 1.47% of its outline.")
hot=den["corrected_violations"]
peak=max(map(max,hot))
assert sum(map(sum,hot))==6638
assert whole["placement"]["hotspot"]["hold_origins"]==135
assert physical["corrected"]["placement"]["hotspot"]["hold_origins"]==6183
def marker_map(x,y,w,i0,j0,cols,rows):
    a=w/cols
    for j in range(rows):
        for i in range(cols):
            k=hot[j0+j][i0+i]
            rect(x+i*a,y+(rows-j-1)*a,a,a,1-.98*(k/peak)**.55)
    rect(x,y,w,rows*a,None,.2,.6)
marker_map(L,189,205,0,0,64,64)
rect(L+18*205/64,189,14*205/64,9*205/64,None,.05,.8)
line(L+32*205/64,189,L+241,189,.5,.5)
line(L+32*205/64,189+9*205/64,L+241,189+268*9/14,.5,.5)
marker_map(L+241,189,268,18,55,14,9)
txt(L,414,"119.112 × 119.088 µm test layout",9.1,"s")
txt(L+241,383,"Enlarged upper region",10,"s")
txt(L+241,402,"Darkest bin contains 437 marker centers.",9,"m",.3)
head(454,"Cell origins inside the marker bounds")
table(478,[218,141,150],[
    ["Within 20.024 × 10.444 µm","1 ns layout","3.5 ns layout"],
    ["All cell origins","2,482","8,538"],
    ["Hold-buffer origins","135","6,183"],
    ["Other origins","2,347","2,355"]],24,emph=(2,))
para(L,604,"The increase is concentrated in cells named for hold repair. The detailed router flags 3,166 end-of-line exclusions, 1,649 corner-spacing conflicts and 1,281 shorts, among other categories. M2 and M3 carry 4,863 markers.",size=10.4)
panel(688,"The next controlled experiment",
      "Redistribute the delay buffers near the affected inputs and repeat routing at the same clock. Compare marker counts and extracted hold slack together. Cell origin counts alone cannot establish cause.",83)
end("DIAGNOSIS    /    physical/corrected/route.drc    /    physical/check.py")


start(13,"Mechanical integration","Eight contact pads needed revision",
      "Keeping the outer package at 100 × 100 mm does not preserve the old thermal contacts. The wider dies and relocated side stacks need new interface material.")
x=L
for i,(title,w,h,oldw,oldh,gap) in enumerate([("Left compute die",22,20,20,20,2),("Left HBM stack",12,12,10,12,2)]):
    x=L+267*i
    rect(x,183,242,196,.96)
    txt(x+12,203,title,10.6,"s")
    k=6.9 if i==0 else 10.9
    xx=x+(242-k*w)/2
    yy=220+(138-k*h)/2
    rect(xx,yy,w*k,h*k,.17,0,.7)
    rect(xx+(w-oldw)*k,yy,oldw*k,oldh*k,.85,.2,.4)
    txt(x+121,yy+k*h/2,"400 of 440" if i==0 else "120 of 144",12,"b",0,"mid")
    txt(x+121,yy+k*h/2+17,"mm² covered",8.7,"m",.2,"mid")
txt(L,398,"Area comparison. Dark strips represent coverage deficits with the R1 pads.",8.5,"m",.27)
head(431,"Package and contact review")
table(451,[213,138,158],[
    ["Check","Earlier design","R2 allocation"],
    ["Interposer","70 × 70 mm","74 × 70 mm"],
    ["Coverage of new contact area","3,232 mm²","3,488 mm²"],
    ["Uncovered area","256 mm²","0 mm² in plan"],
    ["Minimum R2 die or stack clearance","n/a","1 mm"],
    ["Minimum R2 interposer rim","n/a","1 mm"]],23,emph=(3,))
para(L,614,"The assembly has 37 solids. All 666 pair checks found zero volumetric overlap. Its 51 face contacts are geometric. The updated stack-up needs tolerances, material thickness, pressure limits and a measured thermal resistance.",size=10.35)
panel(687,"Carrier boundary",
      "The earlier PCB stays at revision R1. Its mating assumptions, pin map and power paths have not been requalified for R2. The package study supplies no safe power-up instructions.",80)
end("MECHANICAL FILES    /    mechanical/coverage.csv    /    M12-R2-package.step")


start(14,"Evidence and next decisions","What would qualify a full chiplet?",
      "Three reduced circuits exercise specific paths. A complete accelerator still needs a validated implementation from the command processor to every memory interface.",24)
for i,(name,desc) in enumerate([
    ("01   Freeze the hard IP","Obtain licensed process files, compiled multiport SRAM views, both PHY orientations, controller boundaries and a supplier-approved terminal map. Recheck the side PHY first."),
    ("02   Integrate the compute tile","Integrate the vector pipeline, register file, shared feedback, exceptions and scheduling. Test shared-memory contention and accumulation hazards in real RTL."),
    ("03   Close a complete quadrant","Integrate the mesh, clock distribution and supply grid. Extract RC, analyze signal integrity, timing and power across qualified corners, then run independent DRC and LVS."),
    ("04   Requalify the assembled product","Verify the interposer, PCIe channel, power stages and cooling against supplier limits. Inference and full training need separate, measured acceptance tests on hardware.")]):
    y=188+80*i
    txt(L,y,name,12.55,"s")
    para(L,y+19,desc,size=10,lead=13.7,limit=y+62)
head(519,"Reproduction and public sources")
for i,(name,url,short) in enumerate([
    ("X288 M12 R2 source and audit instructions",rev,"GitHub"),
    ("GT2N research platform, pinned revision","https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a","Georgia Tech"),
    ("OpenROAD and detailed routing","https://openroad.readthedocs.io/en/latest/main/src/drt/README.html","OpenROAD"),
    ("OpenRCX parasitic extraction","https://openroad.readthedocs.io/en/latest/main/src/rcx/README.html","OpenROAD"),
    ("SRAM density reference for the separate area model","https://research.tsmc.com/page/memory/4.html","TSMC"),
    ("HBM4E stack sampling announcement","https://news.samsung.com/global/samsung-electronics-begins-shipment-of-industry-first-hbm4e-samples","Samsung"),
    ("Example 12.8 Gb/s HBM4E PHY","https://www.cadence.com/en_US/home/tools/silicon-solutions/design-ip/memory-interface-and-storage-ip/hbm-phy/hbm4e.html","Cadence")]):
    link(550+25*i,name,url,short)
para(L,735,"TSMC publications inform the area sensitivity study only. The physical experiments use the academic GT2N platform. Neither TSMC nor a memory supplier has approved this design.",size=9.6,lead=13.1)
end("ARDOISE X288    /    R2 ENGINEERING PREVIEW    /    NOT FOR FABRICATION")
c.save()
PDF.write_bytes(pdf_buffer.getvalue())
print(PDF.name,len(pdf_buffer.getvalue()))

