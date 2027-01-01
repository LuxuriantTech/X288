"""Build the monochrome M12 R5 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R5-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R5 SRAM integration and model scaling")
c.setSubject("Eight cores, IHP hard SRAM macros and a shared power grid")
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
    txt(R, 37, "M12   /   R5       01 JAN 2027", 8, "t", 0.15, "right")
    line(L, 49, R, 49, 1.3, 0)
    txt(L, 74, f"{n:02d}   /   " + area.upper(), 8.7, "t")
    txt(L, 110, title, sz, "b", limit=D)
    para(L, 134, sub, size=11.2, lead=15.4, font="m", limit=167)


def end(note):
    line(L, 793, R, 793, 0.8, 0)
    txt(L, 811, note, 7.65, "t", limit=433)
    txt(R, 811, f"{num:02d}   /   15", 8.2, "t", align="right")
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



def block(x,y,w,h,top,bot="",dark=False):
    rect(x,y,w,h,.10 if dark else .972,.15,.65)
    txt(x+w/2,y+h/2+(-2 if bot else 3),top,10.2,"s",1 if dark else .06,"mid",w-8)
    if bot: txt(x+w/2,y+h/2+11,bot,8.35,"r",1 if dark else .18,"mid",w-8)


def arrow(x,y,u,v):
    line(x,y,u,v,.95,0)
    a=math.atan2(v-y,u-x)
    for d in (-.43,.43):
        line(u,v,u-5*math.cos(a+d),v-5*math.sin(a+d),.95,0)


def two(y,a,b):
    for j,(label,t) in enumerate((a,b)):
        x=L+266*j
        txt(x,y,label,11.3,"s",limit=243)
        para(x,y+18,t,242,size=10,lead=14.1,limit=y+93)

import viewer
import gzip

study=read("tests/results.json")
runs=study["runs"]
octa=runs["c8_low_parallel"]
four=runs["c4_low_parallel"]
serial=runs["c8_low_serial"]
pg=read("physical/connections.json")
physical=read("physical/results.json")
build=physical["aligned"]
wide=read("tests/large.json")
rev="https://github.com/LuxuriantTech/X288/tree/m12-r5/hardware/m12-r5"
kit="https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26"
def sep(n):return f"{n:,}"
def pct(x):return f"{100*x:.2f}%"
def signed(x):return f"{x:+.3f}".replace("-","−")
def cost(a,b):return pct(1-b/a)


def cover():
    start(1,"Hardware review   /   Shared SRAM","X288 M12 R5","Eight mixed-precision cores connect to sixteen IHP SRAM macros. The same two resident programs run on both the four-core control and the eight-core design.")
    rect(L,178,D,123,.065)
    txt(L+15,203,"CONTROLLER + CORES + IHP FUNCTIONAL MODELS",9,"t",1)
    txt(L+15,241,"35.21% fewer cycles with eight cores",23.5,"b",1,limit=D-27)
    txt(L+15,274,"61,110 cycles fall to 39,592 for the paired workload.",14.6,"m",1)
    metric(L,331,"Payload capacity","16 KiB","Plus 4 KiB of parity")
    metric(L+177,331,"Handwritten digits","1,676 / 1,797","INT8 test predictions")
    metric(L+354,331,"Largest network","76,810","10,250 fitted on the CPU",155)
    head(433,"Three separate questions")
    table(456,[136,188,185],[["Question","Evidence","Boundary"],
        ["Does it compute?","66 RTL runs","Four small models"],
        ["Is power connected?","1,280 supply strips checked","Eight single-port banks"],
        ["Can it be fabricated?","Placed cells and routed nets","No foundry signoff"]],26,left=(0,1,2),size=9.35)
    para(L,593,"The speed comparison uses the same eight banks and the same descriptor stream for each core count. Holding the eight cores fixed, concurrent execution saves 999 cycles against a serial run. The training job itself takes 4,680 cycles longer.",size=10.6)
    panel(680,"Technology decision","R5 uses the IHP SG13G2 130 nm open design kit because it supplies matching macro layouts, logic and timing views. It does not validate the proposed 2 nm accelerator, 576 GB HBM package or a performance advantage over a commercial GPU.",92)
    end("CONTENTS    02–06  Design   /   07–12  Execution   /   13–15  Checks and sources")


def structure():
    start(2,"Architecture   /   Execution paths","From two streams to eight cores","The dispatcher can accept one 80-bit descriptor per stream per cycle. It rotates across cores, lends free contexts and tracks the retirement of each stage.",25.5)
    for i,(name,desc) in enumerate((("BF16 training","Features, gradients and updates"),("INT8 inference","Handwritten digit scores"))):
        x=L+266*i
        block(x,178,243,40,name,desc)
        arrow(x+121,218,x+121,240)
    block(L,241,D,47,"Two input buffers and independent barriers","Three preferred training contexts and one inference context per core",True)
    for i in range(8):
        x=L+64.5*i
        arrow(x+28.75,288,x+28.75,311)
        block(x,312,57.5,50,"Core "+str(i),"4 slots")
        arrow(x+28.75,362,x+28.75,388)
    block(L,389,D,48,"Nine requesters and eight rotating arbiters","One request port per core, plus host access for preload and readback",True)
    for i in range(8):
        x=L+64.5*i
        arrow(x+28.75,437,x+28.75,460)
        block(x,461,57.5,42,"Bank "+str(i),"512 rows")
    head(544,"One datapath per core")
    two(576,("Floating-point training","Each term rounds its operands to BF16 and accumulates into FP32. A descriptor can seed from a prior value, negate an operand, apply ReLU or use a saved activation as a gate."),
             ("Integer inference","DOT2 takes two signed bytes per operand word and adds two products to a 32-bit accumulator. The classifier writes one signed score per class. Host software selects the winning class."))
    panel(691,"Isolation is a software contract","In concurrent runs the lower 2,048 words belong to training and the upper half to inference. Neither stream may overwrite a live dependency. The larger standalone network uses both halves.",80)
    end("SOURCES    rtl/m12_dispatch.v    •    rtl/m12_cluster.v    •    INTERFACE.md")


def sram():
    start(3,"Memory   /   Macro integration","One bank contains two arrays","A 12-bit word address selects a bank and a row. The same operation enables both macros. Eight parity bits protect eight groups of four data bits.")
    block(L,181,D,40,"Accepted request","9 row bits    /    read or write    /    32 data bits",True)
    arrow(L+161,221,L+161,270)
    arrow(L+418,221,L+418,234)
    block(L+329,235,180,25,"Eight XOR reductions")
    arrow(L+418,260,L+418,270)
    block(L,271,309,62,"512 × 32 data","416.64 × 191.34 µm")
    block(L+329,271,180,62,"512 × 8 parity","236.80 × 110.38 µm")
    for x in (L+161,L+418):arrow(x,333,x,355)
    block(L,356,D,43,"Read response and parity check","Save a stalled reply locally so the bank can accept a new request.",True)
    para(L,428,"Each bank can grant one read or write per cycle. Low-bit mapping selects address bits 2 to 0. An alternate mode XORs them with bits 5 to 3. The row stays unchanged. Both share the same 4,096-word capacity.",size=10.1)
    head(495,"Independent memory tests")
    cases=read("memory/results.json")["configurations"]
    data=[["Requesters","Mapping","Reads","Writes","Flushed","Peak grants"]]
    for v in cases:
        data.append([str(v["ports"]),"XOR" if v["xor_bank"] else "Low bits",sep(v["reads"]),sep(v["writes"]),str(v["flushed"]),str(v["peak_grants"])])
    table(514,[95,90,81,81,74,88],data,23,left=(0,1))
    para(L,654,"In each configuration, all 320 individual bit flips and eight cross-group pairs are detected. The 16 same-group pairs escape detection as expected. Parity detects errors and cannot correct them.",size=10.2)
    panel(709,"Capacity trade-off","The additional check bits occupy 4 KiB, up from 512 bytes in R4. Payload remains at 16 KiB.",58)
    end("MEMORY    memory/m12_sram.v    •    memory/models/    •    memory/results.json")


def power():
    start(4,"Physical design   /   Power delivery","How the supply reaches the SRAM","A common nominal 1.20 V rail feeds the array and support logic. Ground uses a separate mesh. The model assumes both positive pins share one supply.",24.5)
    head(190,"From the global mesh to a macro")
    for i,(a,b,tag) in enumerate((("TopMetal2","Horizontal grid","2.20 µm wide"),("TopMetal1","Vertical grid","75.6 µm pitch"),("Metal5","Local stripes","1.60 µm wide"),("Metal4","Macro strips","2.81 µm wide"))):
        y=211+i*38
        rect(L,y,121,28,.12 if i<2 else .90)
        txt(L+60,y+18,a,10.15,"s",1 if i<2 else 0,"mid")
        if i:arrow(L+60,y-10,L+60,y)
        txt(L+141,y+18,b,10.1,"s")
        txt(R,y+18,tag,9.5,"t",align="right")
        line(L+141,y+27,R,y+27,.4,.7)
    para(L,386,"The LEF terminal polygons match Metal4 in both source GDS files. Each of the 1,280 strips has a connection to the correct supply. The checker follows 6,784 arrays of 18 cuts through Metal5. A second check in the final GDS traces each strip to its labeled upper rail.",size=10.2)
    head(461,"Static voltage drop after routing and RC extraction")
    values=[["Load case","Per pair","Grid load¹","VDD loss","VSS rise"]]
    for k in ("1","3"):
        v=build["extracted_power"][k]
        values.append([k+"× assumed",str(7*int(k))+" mW",fmt(v["vectorless_mw"])+" mW",
                       f'{v["VDD"]["worst_mv"]:.3f} mV',f'{v["VSS"]["worst_mv"]:.3f} mV'])
    table(482,[110,90,100,106,103],values,24)
    para(L,577,"¹ Modeled standard-cell load plus eight data and parity pairs. The baseline assigns 5 mW to each data macro and 2 mW to parity. The second case triples those assignments. Logic activity is fixed at 0.10 transitions per clock, with duty 0.5.",size=10.0,lead=14.1)
    para(L,639,"The idealized source grid uses 80 µm bumps at a 260 µm pitch, with interval two. The extrema on VDD and VSS may occur at different cells.",size=10.1)
    panel(698,"Reading the numbers","These estimates cannot establish energy per inference. The solver has no package impedance, workload current trace, transient droop, self-heating or electromigration qualification.",75)
    end("POWER    physical/ir.tcl    •    physical/rails.py    •    physical/aligned/*.csv.gz")



def footprint():
    start(5,"Physical design   /   Die coordinates","Fitting macros around the logic","This map uses the final DEF coordinates. Dark rectangles are data arrays. The lighter rectangles hold parity. Shaded bins count standard-cell origins, independently of cell area.",25.2)
    x=L
    y=188
    w=306
    h=w*build["die_um"][1]/build["die_um"][0]
    density=build["density"]
    mx=max(map(max,density))
    rect(x,y,w,h,1)
    for row,values in enumerate(reversed(density)):
        for col,n in enumerate(values):
            if n:rect(x+col*w/48,y+row*h/48,w/48+.1,h/48+.1,1-.56*(n/mx)**.7)
    for a in pg["macros"]:
        parity="parity" in a["name"]
        x1=x+a["x"]*w/2920000
        y1=y+h-(a["y"]+a["height"])*h/2800000
        width=a["width"]*w/2920000
        height=a["height"]*h/2800000
        rect(x1,y1,width,height,.68 if parity else .04,0,.4)
        if not parity:txt(x1+width/2,y1+height/2+2.7,"B"+a["name"].split("[")[1][0],8,"b",1,"mid")
    rect(x,y,w,h,None,.1,.8)
    for j,(label,val,note) in enumerate((
        ("Die box","2.92 × 2.80","Millimetres in the trial"),
        ("Placed components",sep(build["components"]),"Including 16 hard macros"),
        ("Signal wiring",fmt(build["wire_um"]/1e6)+" m","Detailed routing report"),
        ("Signal vias",sep(build["vias"]),"Reported by the signal router"))):
        metric(L+336,188+j*78,label,val,note,172)
    head(529,"What changed after the first placement")
    two(561,("Pin access","Moving the four lower parity macros by 0.20 µm places their reflected signal pins across the y = 165.48 µm routing track. The router’s off-grid warnings drop from 121 to zero."),
             ("Electrical repair","Changes to buffer insertion reduce global routing violations from 83 to 58. One incremental repair clears those 58. Extraction on the final detailed geometry tests a different network."))
    panel(683,"Layout scope","A separate memory-only top exercises the same sixteen macros and the nine-port arbiter. All three runs finish with zero supported router markers. The router skips LEF58 enclosure rules without CUTCLASS. Independent DRC and LVS remain open.",89)
    end("COORDINATES    physical/aligned/routed.def.gz    •    physical/aligned/layout.json")


def timing():
    start(6,"Physical design   /   Extracted delays","Does the routed design meet 40 ns?","Positive slack means that the tested path meets its constraint. The table uses one interconnect extraction and three combinations of cell and memory timing libraries.",24.3)
    hdr=["Top","Corner","Setup (ns)","Hold (ns)","Setup / hold¹","Limits²"]
    v=[hdr]
    for name,k in (("Memory","memory"),("Initial","initial"),("Aligned","aligned")):
        for i in ("typ","slow","fast"):
            d=physical[k]["timing"][i]
            v.append([name,i,signed(d["setup_ns"]),signed(d["hold_ns"]),
                      str(d["setup_failures"])+" / "+str(d["hold_failures"]),sep(sum(d["violations"].values()))])
    table(180,[95,69,87,83,106,69],v,21.5,emph=(7,8,9),left=(0,1))
    para(L,416,"¹ Failing timing endpoints. ² Total electrical report entries for transition, capacitance and fanout. More than one limit can apply to a pin. Electrical violations prevent signoff even when timing slack is positive.",size=9.7,lead=13.6)
    head(482,"Library conditions and exclusions")
    table(503,[130,115,130,134],[["Case","Supply","Logic","SRAM"],["Typical","1.20 V","25 °C","25 °C"],
         ["Slow","1.08 V","125 °C","125 °C"],["Fast proxy","1.32 V","−40 °C","−55 °C"]],21)
    a=build["timing"]["typ"]
    para(L,612,"The fast libraries use different temperatures. They form a sensitivity case only. All "+sep(a["unannotated"])+" unannotated outputs in the aligned design are unused clock-tree loads. The SRAM reports select all 320 output pins and show the worst paths through them.",size=10,lead=14.2)
    panel(691,"A longer clock period fixes only part of the problem","At 40 ns the slow case misses 12 setup endpoints, all from reset. Repeating at 41 ns gives +0.574 ns setup slack, but 397 slew violations remain. The layout cannot be released for manufacturing.",81)
    end("TIMING    physical/corners.tcl    •    physical/aligned/rules-routed-*.rpt")


def schedules():
    start(7,"Execution   /   Fair comparisons","What do four more cores buy?","The control has four cores, 16 contexts and eight banks. Both hardware configurations receive identical inputs, weights and commands. The first 36 test digits run alongside training.",25)
    table(180,[75,91,105,82,82,74],[["Cores","Bank map","Schedule","Train end","Infer end","Total"]]+[
        [str(n),bname,mode,sep(row["finished"][0]),sep(row["finished"][1]),sep(row["cycles"])]
        for bank,bname in (("low","Low bits"),("xor","XOR"))
        for n in (4,8) for sched,mode in (("serial","Serial"),("parallel","Concurrent"))
        for row in (runs[f"c{n}_{bank}_{sched}"],)],23.8,(2,4,8),left=(0,1,2))
    txt(L,413,"All values are completion cycles from the first submission opportunity. Serial runs train first.",9.35,"m")
    head(453,"Three effects, each with a separate control")
    for j,(title,gain,comment) in enumerate((
        ("Changing the core count","35.21%","Concurrent, low bits. Four cores take 61,110 cycles. Eight cores with 32 contexts take 39,592."),
        ("Changing the schedule","2.46%","Eight cores, low bits. The serial run takes 40,591 cycles. Concurrency saves 999 cycles."),
        ("Changing the bank map","2.89%","Eight cores, concurrent. XOR lowers 39,592 cycles to 38,449. The physical layout uses low bits."))):
        y=491+j*59
        txt(L,y+10,gain,17.4,"b",limit=83)
        txt(L+95,y,title,10.6,"s")
        para(L+95,y+16,comment,D-95,9.65,13.2,limit=y+36)
    panel(685,"The trade-off","Concurrent inference finishes at cycle 7,824, before training. In isolation it occupies 5,679 cycles after training drains. Earlier completion therefore comes with more cycles spent sharing resources.",86)
    end("COMPARISON    tests/results.json    •    Same setup, command order and initial SRAM image")


def load_plot():
    start(8,"Execution   /   Events and stalls","Where the cores spend their time","In the eight-core concurrent run, BF16 and INT8 issue together in 3,354 cycles. Each operation is counted at issue. A stalled request is counted once per port per waiting cycle.",24.7)
    head(191,"Eight-core timeline    /    low-bit mapping")
    bins=[[0,0,0,0] for _ in range(150)]
    events=gzip.decompress((ROOT/"tests/traces/c8_low_parallel.txt.gz").read_bytes()).splitlines()
    for item in events:
        q=item.split()
        if q[0] not in (b"A",b"S",b"R",b"W"):continue
        if q[0]==b"A" and q[3]==b"0":continue
        m=int(q[3])-1 if q[0]==b"A" else 3 if q[0]==b"S" else 2
        bins[int(q[1])*len(bins)//octa["cycles"]][m]+=1
    assert [sum(c[i] for c in bins) for i in range(4)]==[58184,11880,149864,94860]
    left=L+86
    dx=(R-left)/len(bins)
    for i,name in enumerate(("BF16","INT8 DOT2","Transfers","Waiting")):
        y=251+i*46
        mx=max(row[i] for row in bins)
        txt(L,y-12,name,9.5,"s")
        line(left,y,R,y,.5,.5)
        for t,values in enumerate(bins):
            h=34*values[i]/mx
            if h:rect(left+t*dx,y-h,dx+.02,h,.12 if i!=3 else .48)
    for j in range(5):txt(left+(R-left)*j/4,407,sep(9898*j),8.1,"t",.2,"right" if j==4 else "mid" if j else "left")
    txt(L,432,"150 equal time bins. Each row has its own vertical scale. The horizontal axis counts cycles.",9.2,"r")
    head(472,"The shared memory limits scaling")
    v=[["Measure","Four cores","Eight cores"]]
    for k,n in (("stalls","Waiting port cycles"),("cross_core_reads","Reads after another core wrote"),("peak_compute_cores","Peak cores issuing arithmetic"),("eight_bank_cycles","Cycles using all eight banks")):
        v.append([n,sep(four[k]),sep(octa[k])])
    table(492,[245,132,132],v,22.5)
    para(L,634,"All eight cores issue operations during the run, but at most seven do so in a single cycle. Only two cycles grant requests on all eight banks. More banks alone would leave address conflicts and dependencies unresolved.",size=10.4)
    panel(699,"Scope of the counter","The timing excludes writing 2,872 initial words and reading 1,099 final words. It includes descriptor admission, arithmetic, SRAM responses, contention and stage barriers.",73)
    end("EVENTS    tests/traces/c8_low_parallel.txt.gz    •    tests/tb_run.sv")



def digits():
    start(9,"Model 01   /   INT8 inference","Can the cores read handwriting?","A linear classifier trained on 3,823 Optdigits images scores all 1,797 held-out images. Each of its 17,970 signed scores matches the integer reference exactly.",25.5)
    d=study["inference"]
    metric(L,184,"Top-1 accuracy",pct(d["accuracy"]),"1,676 correct predictions")
    metric(L+177,184,"Errors","121","No ties for first place")
    metric(L+354,184,"Resident cycles",sep(d["cycles"]),"50 independent runs",155)
    head(286,"Reference digit by row, predicted digit by column")
    x=L+21
    y=334
    step=26.8
    for i in range(10):
        txt(x+step*(i+.5),y-9,i,8.8,"t",0,"mid")
        txt(x-12,y+step*(i+.5)+3,i,8.8,"t",0,"mid")
        for j,n in enumerate(d["confusion"][i]):
            shade=.11 if i==j else 1-.39*n/16 if n else .97
            rect(x+j*step,y+i*step,step-1,step-1,shade)
            if n:txt(x+step*(j+.5),y+step*(i+.5)+2.6,n,8.55,"s",1 if i==j else 0,"mid")
    xt=L+317
    txt(xt,327,"Two frequent errors",11.1,"s")
    payload=viewer.payload()["digits"]
    for row,(a,b) in enumerate(((1,2),(8,9))):
        vals=[z for z in payload if z[1]==a and z[2].index(max(z[2]))==b]
        top=349+row*105
        txt(xt,top,f"{a} read as {b}    /    {len(vals)} cases",9.6,"m")
        for j,(pixels,_,__) in enumerate(vals[:3]):
            for k,ch in enumerate(pixels):
                rect(xt+65*j+k%8*7.1,top+11+k//8*7.1,7.15,7.15,int(ch,17)/16)
    para(xt,554,"First three examples per error type, in file order. The interactive explorer shows all ten scores for each image.",R-xt,9.3,12.6,limit=601)
    para(L,634,"Each test row supplies 64 pixel counts. A bias and a zero pad bring the vector to 66 entries. DOT2 computes one class score in 33 terms. The host chooses the highest signed score. In the concurrent run, 35 of the first 36 predictions are correct.",size=10.4)
    panel(700,"Computation and classification answer different questions","Every wrong prediction also matches the reference. The 650 fitted coefficients come from regularized linear discriminant analysis on the CPU. R5 only runs the quantized classifier.",72)
    end("DATA    Alpaydin and Kaynak, UCI Optdigits (1998)    •    CC BY 4.0    •    Grayscale images")


def stripe():
    start(10,"Model 02   /   Concurrent training","Which way does the stripe run?","A 16–12–1 network learns to distinguish a horizontal stripe from a vertical one. It shares the SRAM and arithmetic pipelines with the digit classifier during concurrent execution.",25)
    for i,(name,detail,w) in enumerate((("Inputs","16 pixels",119),("Hidden layer","12 ReLU units",143),("Output","Signed score",143))):
        x=[L,L+168,L+366][i]
        block(x,185,w,53,name,detail,i==1)
        if i<2:arrow(x+w,211,x+w+(48 if i==0 else 54),211)
    para(L,266,"The network uses 204 weights and 13 biases. Every parameter changes. Each step computes activations, scores, residuals, gated derivatives and gradients before writing the updated FP32 parameters back to shared SRAM.",size=10.3)
    head(332,"Eight updates over the same four mini-batches")
    batch=study["training"]["batch_loss"]
    for i in range(4):
        x=L+i*130
        for epoch in (0,1):
            v=batch[i+epoch*4]
            h=138*v
            xx=x+15+epoch*43
            rect(xx,477-h,39,h,.12 if not epoch else .64)
            txt(xx+19.5,470-h,f"{v:.3f}",8.2,"t",.1,"mid")
        txt(x+56,496,"Batch "+str(i+1),9.2,"m",.13,"mid")
    line(L,477,R,477,.55,.3)
    txt(L,520,"Loss before the update. Black shows the first pass, gray the second. Each batch contains eight examples.",9.35,"r",limit=D)
    table(543,[121,105,95,96,92],[["Split","Before","After","Initial loss","Final loss"]]+[
        [label,str(a["correct"])+" / 32",str(b["correct"])+" / 32",f'{a["loss"]:.5f}',f'{b["loss"]:.5f}']
        for k,label in (("train","Training"),("heldout","Held out"))
        for a,b in ((study["training"]["initial"][k],study["training"]["final"][k]),)],22.5)
    para(L,636,"Products use BF16 operands. Each fused sum rounds to FP32. The plot uses device residuals. The table uses scores read back from SRAM, with the host computing half the mean squared residual.",size=10.25)
    panel(699,"The holdout contains new noise on familiar patterns","Both splits derive from the same eight clean patterns. Each example and its negative share a label. The 30 correct predictions test robustness to this noise only.",73)
    end("TRAINING    training/train.py    •    6,808 descriptors    •    58,184 BF16 terms")


def wider():
    start(11,"Model 03   /   Standalone training","Loss falls, accuracy slips","The 64–16–10 network has 1,210 parameters. It uses both halves of SRAM. Four gradient steps repeat the first training example of each digit after supervised initialization on the CPU.")
    v=[["Bank map","Cores","Cycles","Port stalls","Peer reads","Stores"]]
    for k in ("c4","c8","c4_xor","c8_xor"):
        r=wide[k]
        v.append(["XOR" if "_" in k else "Low bits",k[1],sep(r["cycles"]),sep(r["stalls"]),sep(r["cross_core_reads"]),sep(r["stores"])])
    table(181,[91,54,94,98,93,79],v,23,emph=(2,4))
    para(L,321,"At the same low-bit mapping, doubling the core count saves 27.61% of cycles. On eight cores, XOR saves another 19,910 cycles and 161,093 waiting port cycles. Every schedule returns the same 1,873 destination words.",size=10.4)
    head(389,"Which weights changed?")
    para(L,421,"The program computes all 1,210 gradients in five tiles of 242. Twelve centered input features are zero across the ten examples. Their 192 first-layer weights stay fixed. All other 1,018 parameters change, including the 26 biases.",size=10.35)
    head(487,"Check the full test split before claiming an improvement")
    v=[["Evaluation","Correct before","Correct after","Initial loss","Final loss"]]
    for k,label in (("train","Training / RTL"),("heldout","Subset / RTL"),(None,"Full split / CPU")):
        values=wide["result"] if k else wide["cpu_full_test"]
        a,b=[values[m][k] if k else values[m] for m in ("initial","final")]
        v.append([label]+[sep(r["correct"])+" / "+sep(r["samples"]) for r in (a,b)]+[f'{r["loss"]:.5f}' for r in (a,b)])
    table(506,[116,109,102,92,90],v,23.2,emph=(3,))
    para(L,625,"The 20 test examples in the RTL stream miss a decline of six correct classifications. The CPU evaluates all 1,797 images using the parameters read back from SRAM. Top-1 accuracy falls from 88.70% to 88.37%.",size=10.4)
    panel(697,"Why the two metrics can diverge","Squared error considers every score. Accuracy depends on which score wins. Four updates on one batch do not establish convergence or generalization.",75)
    end("NETWORK    network/mlp.py    •    tests/large.json    •    169,340 BF16 terms per run")


def streamed():
    start(12,"Model 04   /   Streamed inference","A model that exceeds the SRAM","A 64–1,024–10 network has 76,810 parameters. At one 32-bit word per parameter, its weights and biases occupy 300 KiB. Only one tile of the two layers needs to fit alongside the inputs.")
    data=read("stream/results.json")
    cpu=read("stream/fit.json")["cpu"]
    a,b=data["low"],data["xor"]
    assert a["correct"]==b["correct"] and a["predictions"]==b["predictions"]
    head(187,"One continuous simulation per combination")
    block(L,211,137,53,"Load 15 images","Seed 150 scores")
    block(L+170,211,172,53,"Replace 2,400 weights","Run 32 hidden units",True)
    block(L+375,211,134,53,"Accumulate","150 partial scores")
    arrow(L+137,237,L+169,237)
    arrow(L+342,237,L+374,237)
    line(L+442,264,L+442,282)
    line(L+442,282,L+256,282)
    arrow(L+256,282,L+256,265)
    txt(L+347,300,"32 tiles",8.6,"t",.12,"mid")
    para(L,327,"The host supplies new weights only after the previous tile drains. The interface writes 77,925 words and reads back 150 scores. Inputs and running sums remain in SRAM. In burst mode, a new request can share a cycle with the preceding response.",size=10.4)
    table(392,[122,98,100,103,86],[["Map / host","Execution","Host I/O","Total","I/O share"]]+[
        [label,sep(r["execution"]),sep(r["transfers"]),sep(r["total"]),pct(r["transfers"]/r["total"])]
        for label,r in (("Low / single",a),("XOR / single",b),("Low / burst",data["low_burst"]),("XOR / burst",data["xor_burst"]))],18.8)
    para(L,507,"Cycles include descriptor issue and exclude reset. Bursts save 78,042 host cycles. All four runs match 20,160 writes each. The driver assumes no external memory latency or host stalls.",size=9.95,lead=13.3,limit=536)
    head(561,"Two different levels of coverage")
    two(593,("Eight-core RTL",f'Both maps classify {a["correct"]} of the first 15 test images correctly. Each run performs 1,152,000 BF16 product terms. The 150 final scores match the separate CPU calculation.'),
             ("Full split on the CPU",f'The CPU classifies {sep(cpu["correct"])} of 1,797 images correctly ({pct(cpu["correct"]/1797)}). The RTL sample is too small to establish that accuracy or to measure throughput across the split.'))
    panel(698,"Only the last layer is fitted","A fixed random projection feeds ReLU units. Ridge regression on 3,823 training rows fits 10,250 output weights and biases. The hardware executes both layers at inference time.",74)
    end("TILING    stream/run.py    •    stream/tb_stream.sv    •    stream/fit.py with NumPy")


def verification():
    start(13,"Verification   /   Independent checks","What would expose a fault?","The external driver supplies initial words and descriptors. Reference answers stay in Python. A mismatch in a store, an illegal transfer or a missing completion fails the resident replay.")
    head(190,"How much evidence is in the archive?")
    table(211,[175,65,269],[
        ["Workload","Runs","Comparison"],
        ["Paired programs","8","2 core counts × 2 maps × 2 schedules"],
        ["Optdigits / INT8","50","All 1,797 test images and all 17,970 scores"],
        ["Optdigits / 1,210 parameters","4","2 core counts × 2 maps, 13,064 writes each"],
        ["Optdigits / 76,810 parameters","4","2 maps × 2 host schedules, 32 tiles per run"],
        ["Additional mapped checks","2","1,099 final words per placed logic netlist"]
        ],24,emph=(5,),left=(0,2),size=9.4)
    para(L,382,"Both mapped runs match the eight-core RTL at 39,592 cycles. Their netlists are byte-identical to their respective routed Verilog. The cell functions and IHP arrays model no propagation delays. All 2,048 macro signal pins match the corresponding DEF nets.",size=10.2)
    head(455,"Deliberate faults that the checks must catch")
    notes=[
        ("15","RTL changes","Eleven dispatcher mutations and four memory mutations must each trigger their assigned failure."),
        ("11","Trace edits","Seven resident checks cover corrupted command, cycle and memory events. Four tiled checks alter stores, host counts, readback and total cycles."),
        ("6","Physical edits","Four DEF tests challenge rail assignments, contacts and straps. Two signal tests change the data bus order and BIST enable."),
        ("2","GDS edits","On the memory-only design, a metal bridge shorts the rails. Removing the upper vias cuts both paths. Each altered copy must fail.")]
    for i,(count,title,note) in enumerate(notes):
        y=491+49*i
        txt(L,y+7,count,16.3,"b")
        txt(L+38,y+4,title,10,"s")
        para(L+151,y,note,D-151,size=9.6,lead=12.4,limit=y+28)
    panel(691,"The extraction has a defined boundary","KLayout follows touching shapes from Metal4 through TopMetal2. It finds separate paths to the two supply labels on both upper metals. Devices, lower metal and whole-chip LVS require separate checks.",81)
    end("COVERAGE    rtl/audit.py    •    memory/audit.py    •    physical/probe.py    •    tests/")


def reproduce():
    start(14,"Reproduction   /   Commands","How to reproduce the study","Run from hardware/m12-r5 or the extracted release directory. Start with the archive audit before rebuilding any outputs. The standard checks work offline with Python 3.11 or newer.")
    head(186,"Check the stored evidence, then repeat the simulations")
    cmds=[
        ("python -B -S audit.py","Check hashes, recompute references, inspect every archived trace and verify the physical records."),
        ("python -B -S audit.py --rtl","Also run the component benches, fault tests and three resident workloads with Icarus Verilog and vvp."),
        ("python -B -S audit.py --full","Repeat all 66 RTL runs. The 32-tile model is the longest. Both host schedules and both address maps run."),
        ("python -B stream/fit.py","Optional. Use NumPy to refit the output layer and compare every test logit through its digest.")]
    for i,(cmd,note) in enumerate(cmds):
        y=215+i*63
        txt(L,y,cmd,10,"t",limit=D)
        para(L,y+17,note,size=9.65,lead=12.8,limit=y+34)
    head(480,"Rebuild the physical checks on Linux")
    para(L,511,"Place pinned technology files in a fresh directory. The download checks each size and SHA-256 digest. Use new output paths for each run. The two shell variables below must name directories outside the archive.",size=10.2)
    rect(L,561,D,73,.94)
    for i,t in enumerate(('python3 -B physical/replay.py --platform "$KIT" --fetch',
                          'python3 -B physical/replay.py --platform "$KIT" --run aligned '+chr(92),
                          '    --stage extract --out "$BUILD"')):
        txt(L+10,581+18*i,t,9.25,"t",limit=D-20)
    para(L,656,"The extract stage imports the archived DEF, extracts one RC network and checks three library cases. See physical/README.md for synthesis, cell simulation, voltage analysis, routing, GDS export and independent supply tracing.",size=10.2)
    panel(706,"Tool versions used for the evidence","Icarus 12 and 13, Yosys 0.33, OpenROAD 26Q4-5229-g4460b8d2ae, KLayout 0.30.14 and NumPy 2.5.1. Different tool builds can change placement and timing.",66)
    end("REPLAY    SHA256SUMS    •    audit.py    •    physical/sources.json    •    INTERFACE.md")


def references():
    start(15,"Review   /   Design limits","What still blocks fabrication?","R5 integrates public 130 nm SRAM layouts into a routed compute block. Manufacturing would require a qualified process, complete electrical checks and a package-level design.",24.8)
    head(190,"Engineering work in order of dependency")
    for j,(title,note) in enumerate((
        ("Resolve physical violations","Shorten the reset path and repair slow transitions. Re-extract at qualified interconnect corners with matched logic and memory libraries."),
        ("Verify the supply under load","Replace assumed loads with characterized SRAM currents. Simulate switching, package impedance and thermal limits. Check current density, test access and power sequencing."),
        ("Close the design and test a device","Complete foundry DRC and LVS, antenna, density, design-for-test and I/O checks. Fabricate and measure before claiming frequency, energy or cost."))):
        y=223+76*j
        txt(L,y,f"0{j+1}",10.2,"t",.3)
        txt(L+35,y,title,11.2,"s")
        para(L+35,y+18,note,w=D-35,size=10,lead=13.4,limit=y+47)
    head(462,"Sources and reproducible artifacts")
    for i,(name,desc,url) in enumerate((
        ("X288 M12 R5","Release tree, source, traces and physical reports",rev),
        ("IHP Open PDK","SG13G2 process, standard cells and SRAM views",kit),
        ("OpenROAD flow","Pinned RC and routing platform files","https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/tree/81d3e8f335dfeac866a6e60726a3b3be13dd0e12/flow/platforms/ihp-sg13g2"),
        ("PDNSim","Static power-grid analysis","https://openroad.readthedocs.io/en/latest/main/src/psm/README.html"),
        ("KLayout","Layout-based connectivity extraction","https://www.klayout.de/doc-qt5/code/class_LayoutToNetlist.html"),
        ("Yosys","Synthesis and standard-cell mapping","https://github.com/YosysHQ/yosys"),
        ("UCI Optdigits","E. Alpaydin and C. Kaynak (1998), DOI 10.24432/C50P49","https://doi.org/10.24432/C50P49"),
        ("CC BY 4.0","Dataset license, including adapted digit renderings","https://creativecommons.org/licenses/by/4.0/"))):
        y=493+23.4*i
        txt(L,y,name,9.5,"s",limit=130)
        line(L,y+2,L+fm.stringWidth(name,"s",9.5),y+2,.45)
        txt(L+135,y,desc,9.5,"r",limit=D-135)
        c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
    panel(696,"No extrapolation to a commercial GPU","This study establishes neither 2 nm feasibility nor HBM integration. It does not measure a large language model, train a transformer or establish a performance lead over NVIDIA hardware.",76)
    end("X288   /   M12 R5    •    Hardware research prerelease    •    License details in NOTICE")


for render in (cover,structure,sram,power,footprint,timing,schedules,load_plot,digits,stripe,wider,
               streamed,verification,reproduce,references):
    render()
c.save()
PDF.write_bytes(pdf_buffer.getvalue())
