"""Build the monochrome M12 R3 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R3-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R3 compute die and memory interfaces")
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
    txt(R, 37, "M12   /   R3       01 JAN 2027", 8, "t", 0.15, "right")
    line(L, 49, R, 49, 1.3, 0)
    txt(L, 74, f"{n:02d}   /   " + area.upper(), 8.7, "t")
    txt(L, 110, title, sz, "b", limit=D)
    para(L, 134, sub, size=11.2, lead=15.4, font="m", limit=167)


def end(note):
    line(L, 793, R, 793, 0.8, 0)
    txt(L, 811, note, 7.65, "t", limit=433)
    txt(R, 811, f"{num:02d}   /   12", 8.2, "t", align="right")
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


keys=["core","tile","control","engine"]
names=["Mixed core","Ordered tile","R2 reroute","R3 engine"]
phys=read("physical/results.json")
clock=read("physical/periods.json")
trials=read("physical/trials.json")
diagnosis=read("diagnosis/results.json")
engine=read("diagnosis/engine.json")
control=read("diagnosis/control.json")
dens=read("physical/density.json")
ref=diagnosis["corrected"]
rev="https://github.com/LuxuriantTech/X288/tree/m12-r3/hardware/m12-r3/"
def ps(d):return f"{d:+.3f}".replace("-","−")
def t(k,n="0"):return phys[k]["extracted"][n]
def good(k):return phys[k]["nominal_screen"]
def pair(k,n="0"):return " / ".join(ps(t(k,n)[a+"_ps"]) for a in ("setup","hold"))
def tag(k):return "Pass" if good(k) else "Fail"


def overview():
    start(1,"Engineering review   /   Hardware preview","X288 M12 R3","Three experiments test where the design can grow. A fourth, the rerouted R2 control, separates the effect of placement from changes to the logic.")
    rect(L,180,D,123,.065)
    txt(L+15,205,"DESIGN QUESTION     /     01 JANUARY 2027",9,"t",1)
    txt(L+15,241,"Can the request path run faster",24,"b",1)
    txt(L+15,271,"without crowding the memory edge?",24,"b",1)
    metric(L,334,"Local compute","1.00 ns","Core and tile design period")
    metric(L+177,334,"Request fabric","64 engines","Three independent arbiters")
    metric(L+354,334,"PHY width","+0.30 mm","After two 0.20 mm reserves",155)
    head(441,"What passed the nominal timing and routing screen")
    table(465,[142,78,87,87,53,62],[["Test vehicle","Period, ps","Setup, ps","Hold, ps","Flags","Result"]]+
        [[label,str(phys[k]["period_ps"]),ps(t(k)["setup_ps"]),ps(t(k)["hold_ps"]),str(phys[k]["markers"]),tag(k)] for k,label in zip(keys,names)],25,emph=(4,))
    para(L,615,"A pass requires nonnegative setup and hold slack after parasitic extraction, no supported router markers and an empty electrical violation report. The tests use one academic GT2N library at 0.7 V and 25 °C. The router omits some enclosure checks on V1 through V8.",size=10.4)
    panel(693,"Scope of this release","The 576 GB target assumes twelve 48 GB stacks. The mapped logic occupies small test blocks. No complete GPU, supplier memory interface or manufactured chip has been demonstrated.",78)
    end("READING GUIDE    02–05  Logic     06–09  Layout     10–11  Memory     12  Replay")


def request():
    start(2,"Architecture   /   INT8 fabric","A registered memory request","R2 selected a requester, computed an address and reduced parity in one path. R3 groups the engines by stripe and adds an explicit offer stage.")
    block(L,184,D,40,"Descriptor and address split","256-byte records   /   five radix-64 steps plus launch",True)
    for i,(n,example) in enumerate(((22,"0, 3, 6 … 63"),(21,"1, 4, 7 … 61"),(21,"2, 5, 8 … 62"))):
        x=L+176*i
        arrow(x+78.5,224,x+78.5,248)
        block(x,248,157,45,f"Stripe {i}   /   {n} engines",example)
        arrow(x+78.5,293,x+78.5,313)
        block(x,313,157,44,"Round-robin grant","Owner and slot reservation")
        arrow(x+78.5,357,x+78.5,377)
        block(x,377,157,44,"Payload register","Row, data and operation")
        arrow(x+78.5,421,x+78.5,441)
        block(x,441,157,44,"Offer register","Valid, request and parity",True)
        arrow(x+78.5,485,x+78.5,506)
    block(L,506,D,41,"Rotate three stripe interfaces onto three physical ports","One outstanding transaction per port   /   64-bit reply plus status and parity")
    two(586,("When a peer stalls","The offer and its owner stay stable. An internal grant reserves a slot. Only valid and ready together transfer a request."),("When a reply arrives","The returning data and integrity check follow the stored owner. The next offer may enter on that edge. Delivery takes one more cycle."))
    panel(693,"What the drawing omits","The reverse path registers replies within each stripe. An error terminates the affected engine. The other engines can finish. The separate BF16 core on page 4 is outside this fabric.",78)
    end("RTL    engine/m12_chiplet.v    •    64 signed INT8 dot products, concurrent service")


def latency():
    start(3,"Protocol   /   Matched cases","The pipeline costs cycles","The first twelve input records are byte-identical to R2. The revised issue schedule changes when each peer supplies backpressure. Delay sequences can therefore differ.")
    head(197,"Service interval in rising clock edges")
    table(218,[211,76,76,72,74],[["Stimulus","R2","R3","Change","Stores"],["Eight beats, ideal peer","397","407","+10","64"],["Eight beats with stalls","817","814","−3","64"],["Final address, 31 beats","2,656","2,672","+16","64"],["Mixed faults","657","664","+7","62"]],27,emph=(1,))
    txt(L,384,"Critical port in the ideal case",13,"b")
    for x,w,a,b in [(L,136,"22 engines","busiest stripe"),(L+160,158,"× 9 transactions","eight reads and one store"),(L+342,167,"× 2 cycles","per transaction")]:
        block(x,403,w,49,a,b)
    arrow(L+136,427,L+160,427)
    arrow(L+318,427,L+342,427)
    block(L,470,D,46,"396 service cycles   +   11 setup and completion cycles   =   407","The bench stops counting when completion becomes visible.",True)
    two(554,("Checks beyond the original twelve","Eight additional cases cover reset, a held completion, write stalls, delayed replies and simultaneous errors. Ten injected RTL defects must fail the test."),("Why the clock matters","On the ideal case, R3 needs a period below 397 / 407 of the R2 period to offset its extra cycles. At a hypothetical R2 period of 3.5 ns, that threshold is 3.414 ns."))
    panel(686,"Interpretation","Cycle counts come from simulation. The timing trials on pages 7–9 use static path delays. Multiplying the two gives a scenario estimate, with no measured throughput, memory energy or tokens per second.",85)
    end("REPLAY    engine/oracle.py    •    tb_chiplet.sv    •    results.json")


def corepage():
    start(4,"Compute   /   Mixed precision","Four local accumulators","The new core accepts one command stream. Its four 32-bit accumulator words store raw bits. The caller must load a suitable value when switching formats.")
    block(L,182,D,44,"Command handshake and parity","2-bit operation   /   2-bit ID   /   two 16-bit operands   /   XOR parity",True)
    for i,(a,b) in enumerate((("BF16 multiply-add","One FP32 rounding"),("INT8 dot pair","Two signed products"),("LOAD or READ","Raw 32-bit word"))):
        x=L+i*176
        arrow(x+78.5,226,x+78.5,249)
        block(x,249,157,44,a,b)
        line(x+78.5,293,x+78.5,304)
    line(L+78.5,304,R-78.5,304,.95)
    arrow(L+114,304,L+114,316)
    arrow(R-114,304,R-114,316)
    block(L,316,228,48,"Four 32-bit accumulators","ID selects the destination")
    block(R-228,316,228,48,"Ordered response FIFO","Six entries with backpressure")
    arrow(L+228,340,R-228,340)
    head(408,"Arithmetic and fault behavior")
    table(429,[147,362],[["Condition","Effect"],["Normal BF16","Round to nearest even. Inexact results carry a flag."],["Tiny or overflowing result","Preserve the word and flag the exception."],["NaN, infinity, subnormal","Reject nonzero subnormals and nonfinite arithmetic inputs."],["DOT2","Accumulate modulo 2³². Both products use signed bytes."],["Payload parity mismatch","Return an error and preserve the selected accumulator."]],24,left=(0,1),size=9.35)
    para(L,604,"The test accepts 7,816 commands over 17,867 cycles. It checks 7,751 ordered results and accounts for 65 commands flushed on reset. It includes 4,266 cycles with held responses and rejects nine RTL mutations.",size=10.5)
    panel(683,"Bounded guarantees","A separate scheduling model explores 5,514 states and 55,140 non-reset edges. It checks queue behavior only. The arithmetic omits gradual underflow and NaN propagation. Parity can miss even-bit errors.",88)
    end("IMPLEMENTATION    core/m12_core.v    •    m12_bf16_mac.v    •    results.json")


def tilepage():
    start(5,"Integration   /   Ordered tile","From memory to a stored result","The tile wraps the same core with a memory request sequencer. It uses context zero and waits for each arithmetic reply, keeping the sum in the original operand order.")
    head(189,"One 256-byte record inside a 48 GB address window")
    rect(L,219,D,42,.92,0)
    for i in range(1,32):line(L+i*D/32,219,L+i*D/32,261,.4,.32)
    rect(R-D/32,219,D/32,42,.08)
    txt(L,281,"0    /    up to 31 input words of 64 bits",9.15,"t")
    txt(R,281,"248    /    store",9.15,"t",align="right")
    for i,(a,b) in enumerate((("1   Read","Fetch one beat"),("2   Issue","Two operations"),("3   Repeat","Wait for replies"),("4   Write","Wait for ack"))):
        x=L+i*132
        block(x,316,113,51,a,b,i==3)
        if i<3:arrow(x+113,341,x+132,341)
    para(L,397,"Each beat holds two BF16 operand pairs or four signed INT8 pairs. A valid base is a multiple of 256 bytes. The last legal record starts at byte 47,999,999,744. Acknowledgement matters because an error can arrive after a write has reached memory.",size=10.5)
    head(475,"Observed in the job trace")
    table(495,[211,90,208],[["Event","Count","Check"],["Jobs offered","92","88 completions and 4 resets"],["Successful completions","77","11 reported errors"],["Read requests","1,080","2,776 request-stall cycles"],["Write requests","80","578 completion-stall cycles"]],24,left=(0,2))
    para(L,644,"Twelve injected RTL defects fail the regression. Both the RTL and the mapped cells reproduce the 24,223-cycle trace. The memory peer is a testbench model.",size=10.4)
    panel(699,"Why the tile can show more slack than the core","Synthesis can remove unused contexts and control logic. This specialization cannot serve as a timing estimate for four active contexts or a replicated array.",72)
    end("INTEGRATION    tile/m12_tile.v    •    92 jobs    •    one group-local port")


def crowd():
    start(6,"Diagnosis   /   R2 control","Where R2 ran out of room","In the R2 repair, 4,918 of 6,638 router markers mention a link from one hold buffer to a single other hold buffer. Changing only a fanout limit would miss most of them.")
    head(193,"Peak occupancy of a complete 5 × 5 µm bin")
    for j,(key,d) in enumerate(zip(("R2 published","R2 reroute","R3 engine"),(ref,control,engine))):
        y=225+j*34
        f=d["placement"]["densest_full_5um_tiles"][0]["occupied_pct"]
        txt(L,y+12,key,9.7,"m")
        rect(L+103,y,338,16,.91)
        rect(L+103,y,3.38*f,16,.07 if j==0 else .44)
        txt(R,y+12,f"{f:.2f}%",9.7,"t",align="right")
    table(350,[192,105,106,106],[["Placement statistic","R2 published","R2 reroute","R3 engine"]]+
        [[label,*[f"{get(d):,}" for d in (ref,control,engine)]] for label,get in [
         ("Instances",lambda d:d["placement"]["cells"]),
         ("All hold buffers",lambda d:d["placement"]["hold_cells"]),
         ("Hold origins in R2 window",lambda d:d["placement"]["reference_window"]["hold_origins"])]]
        +[["Final supported markers","6,638","0","0"]],25,emph=(3,))
    para(L,506,"The window spans x = 36.335 to 56.359 µm and y = 106.412 to 116.856 µm. It was chosen after observing R2. The maximum over all complete bins is a separate check against simply moving a hotspot.",size=10.4)
    two(586,("Physical control","The control starts with the published R2 corrected DEF, strips its signal routing and fixes the clock and register locations. The buffer-collapsed connection digest stays identical."),("Change in logic","R3 has a different connection digest and a slightly larger outline. The two reroutes use the same spreading method. Their full difference cannot be attributed to one RTL edit."))
    panel(698,"Routing alone can mislead","The R2 reroute has zero final supported markers yet still fails output setup and register hold. It is the negative control throughout this report.",73)
    end("SOURCE    diagnosis/audit.py    •    results.json    •    control.json    •    engine.json")


def mapbox(x,y,k,w):
    grid=dens[k+"_occupancy"]
    rect(x,y,w,w,1,.1)
    step=w/64
    for j,row in enumerate(grid):
        for i,v in enumerate(row):
            if v:rect(x+step*i,y+step*(63-j),step+.04,step+.04,1-min(v/64,1)*.92)
    rect(x,y,w,w,None,.1)
    txt(x,y+w+17,"R2 reroute" if k=="control" else "R3 engine",11,"b")
    d=phys[k]["placement"]
    txt(x+w,y+w+17,f'{d["width_um"]:.3f} × {d["height_um"]:.3f} µm',8.4,"t",.25,"right")


def routing():
    start(7,"Physical design   /   DEF inspection","Comparing the routed blocks","Each square counts cell origins on its own 64 × 64 grid. Darker squares contain more cells, up to 64 per bin. These are isolated blocks at a fraction of the proposed die scale.")
    mapbox(L,183,"control",235)
    mapbox(R-235,183,"engine",235)
    table(466,[204,151,154],[["Final physical evidence","R2 reroute","R3 engine"]]+
        [[label]+[f"{f(phys[k]):,}" for k in ("control","engine")] for label,f in [
          ("Sequential cells",lambda d:d["placement"]["sequential"]),("Nets with route geometry",lambda d:d["placement"]["nets_with_geometry"]),
          ("Signal wire length, µm",lambda d:d["wire_um"]),("Vias reported by router",lambda d:d["vias"]),
          ("Unloaded signal outputs",lambda d:d["unloaded_outputs"]),("Clock load dummies",lambda d:d["clock_dummies"])]],22,emph=(3,))
    para(L,650,"A separate DEF scan checks row polarity, site alignment, boundaries, overlaps and the presence of route geometry on multi-terminal nets. Unannotated outputs must be unloaded. No driver is partly annotated.",size=10.1)
    panel(702,"Review boundary","The scan counts geometry. It cannot certify continuity or foundry rules. There is no power grid, SRAM macro, HBM PHY, package parasitic model or production verification deck in these blocks.",71)
    end("LAYOUT    physical/density.json    •    64 × 64 bins per block    •    origin at lower left")


def repairs():
    start(8,"Implementation   /   Repair sequence","Repair after extracting the wires","Timing estimated from global routing was optimistic. On the first anchored R3 layout, hold slack fell from +15.55 ps to −24.624 ps after the detailed wires were extracted.")
    head(193,"Three successive layouts of the same R3 logic")
    table(215,[167,80,85,91,86],[["Stage","Added","Setup, ps","Hold, ps","Hold fails"],
        ["Anchored placement","3,419","+744.991","−24.624","20"],
        ["Repair from extraction","78","+737.640","+1.409","0"],
        ["Repair with delay shifts","124","+737.311","+8.940","0"]],26,emph=(3,))
    para(L,346,"Added counts are new hold buffers at each stage. The last pass used a 5% shift to choose repairs. All three rows above use nominal delays, the same 3.5 ns period and propagated clocks.",size=10.4)
    head(412,"Why the intermediate attempts matter")
    for i,(tag0,title,body) in enumerate((
        ("01","Spreading the right cells","Padding the R2 layout uniformly left 8,679 units of global overflow. Moving only hold buffers left 43,200. Anchoring clock cells and registers freed space without moving the clock sinks."),
        ("02","Independent orientation check","The first anchored R3 route had 217 rail orientation mismatches despite zero supported markers. The first repair realigned 228 cells including additions. The final pass realigned 12."),
        ("03","Recovering access to pins","The router stopped at pins on three rows. Clearing existing signal routes attached to these rows and to realigned cells allowed local rerouting. The final repair touched 1,228 signal wires."))):
        y=439+i*87
        rect(L,y,32,28,.12)
        txt(L+16,y+18,tag0,10,"t",1,"mid")
        txt(L+46,y+11,title,11.7,"s")
        para(L+46,y+29,body,D-46,size=9.95,lead=13.7,limit=y+74)
    panel(706,"Final router sequence","The last R3 pass went from 7,158 markers to 292, 227, 10 and zero. OpenROAD skipped LEF58 enclosure cases without CUTCLASS on V1–V8.",65)
    end("AUDIT TRAIL    physical/trials.json    •    Includes failed global and detailed routes")


def speed():
    start(9,"Timing   /   Sensitivity","The 2.85 ns operating hypothesis","At 2.85 ns the R3 engine retains positive slack with early and late cell delays shifted by 5%. At 2.80 ns the shifted setup path fails. Wire delays remain unchanged.")
    head(192,"Reopen the same extracted design and vary only the period")
    data=[]
    for typ,cond,points in [("engine","Nominal",[3500,2850,2800,2750,1000]),("engine_5","Shifted 5%",[3500,2850,2800])]:
        for d in clock[typ]:
            if d["period_ps"] in points:
                data.append([cond,f'{d["period_ps"]:,}',ps(d["setup_ps"]),ps(d["hold_ps"]),f'{d["setup_failures"]:,}'])
    table(214,[122,89,97,96,105],[["R3 engine","Period, ps","Setup, ps","Hold, ps","Setup fails"]]+data,22,emph=(2,7))
    head(450,"Setup and hold slack in ps at the original design periods")
    table(473,[109,134,133,133],[["Block","Nominal","3% shift","5% shift"]]+[[v,*[pair(k,n) for n in ("0","3","5")]] for k,v in zip(keys,names)],23,size=9.1)
    para(L,615,"The standalone core passes at 950 ps by 0.629 ps and fails at 900 ps. The ordered tile passes at 900 ps and fails at 850 ps. Both keep less than 0.5 ps of hold margin under the 5% stress at their 1 ns design period.",size=10.25)
    panel(686,"Estimated service time for the ideal peer","407 cycles at 2.85 ns would take 1.160 µs. The R2 reroute fails timing even at 3.5 ns, so its 397-cycle result cannot serve as a measured hardware baseline. No 1 GHz claim is supported for the 64-engine design.",85)
    end("STATIC TIMING    physical/periods.json    •    One library corner    •    No silicon frequency")


def memory():
    start(10,"Package   /   Interface width","Recovering 300 µm of width","The interposer and body positions stay fixed. Move the paired PHYs 50 µm toward each other and the side PHY 150 µm toward HOST on each die. Move the corresponding controllers with them.")
    x=L;y=190;scale=3.63
    for z in rows("hbm/r2/package.csv"):
        k=z["kind"]
        if k=="substrate":continue
        a=x+(37+float(z["x_min"]))*scale
        b=y+(35-float(z["y_max"]))*scale
        w=float(z["width"])*scale
        h=float(z["depth"])*scale
        rect(a,b,w,h,{"logic":.13,"memory":.9,"interposer":1}[k],.15,.7)
        if k!="interposer":txt(a+w/2,b+h/2+3,z["ref"],9.3,"s",1 if k=="logic" else .05,"mid")
    txt(R-212,y+12,"Package reservations",12.3,"s")
    para(R-212,y+34,"Four 22 × 20 mm compute rectangles sit beside twelve 12 × 12 mm stack bodies on a 74 × 70 mm interposer. The substrate measures 100 × 100 mm.",212,size=10.1,lead=14.1)
    txt(R-212,y+134,"Side opening",12.3,"s")
    para(R-212,y+155,"BOOT and HOST leave 9.70 mm. The PHY uses 9.00 mm. Two 0.20 mm end reserves leave 0.30 mm, split evenly when centered.",212,size=10.1,lead=14.1)
    txt(R-212,y+246,"12 × 48 GB = 576 GB target",10.35,"t")
    head(481,"Comparison at the same end reserve")
    table(503,[141,96,94,83,95],[["Candidate","Common, µm","H2 only, µm","Rim, µm","Motion, µm"]]+
          [[label,*[f'{data[f]:,}' for f in ("common_residual_um","H2_residual_um","min_memory_rim_um","sum_abs_phy_moves_um")]]
           for label,data in zip(("R2","Move H2 only","Selected","Recenter all"),read("hbm/results.json")["variants"].values())],23,emph=(3,))
    para(L,644,"Motion sums the absolute displacement of all twelve PHY centers. Matched controllers add the same displacement. Full recentering improves the smallest rim by 30 µm but requires 2.2 times as much PHY motion.",size=10.1)
    panel(706,"If the logic pinout must stay fixed","Move H2 only. The side opening still gains 300 µm. Across all twelve interfaces the common width gain then falls to 200 µm.",65)
    end("GEOMETRY    hbm/r2/package.csv    •    Bodies to scale    •    No supplier footprint")


def stream():
    start(11,"Interposer   /   GDS inspection","The cost of moving one column","H1 needs 19 pitches of relative shift. Keeping the old indices after the move would leave a 260 µm rim, below the assumed 300 µm limit. Moving one run of logic pins restores 305 µm.")
    head(189,"H1 assignment on a 45 µm column pitch")
    for i,(a,first,last) in enumerate((("R2 logic",20,179),("R3 logic",19,178),("Memory",38,197))):
        y=221+i*35
        txt(L,y+12,a,9.6,"s")
        x=L+84;w=337
        rect(x,y,w,16,.93,.35)
        rect(x+first*w/200,y,(last-first+1)*w/200,16,.12 if i==1 else .49)
        txt(R,y+12,f"{first}–{last}",9.5,"t",align="right")
    para(L,349,"The four H1 interfaces change 10,240 logic signal assignments. Their matching memory fields move by 5 µm in package coordinates. The longest planar centerline remains 8.283 mm.",size=10.4)
    head(415,"KLayout readback of the planning stream")
    table(436,[182,112,215],[["Object","Count","Check"],["Signal paths","30,720","Three segments per signal"],["Site rectangles","192,000","Six site classes at both ends"],["Other rectangles","113","Package and clearance geometry"],["Expanded shapes","222,833","Five cells and 180 arrays"],["Regions per signal layer","7,680","Four separate routing layers"]],23,left=(0,2))
    para(L,601,"No modeled trace falls below 3 µm width or 4 µm separation. At 4.001 µm, the spacing test flags 5,748 edge pairs on each layer. Four independent 1 nm edits to temporary copies are detected.",size=10.35)
    panel(682,"Five micrometres of rim margin is a supplier question","The layers use ideal projections. The study leaves power and return paths, vertical escape, impedance, coupling, HBM training, repair lanes, thermal behavior and manufacturing tolerances unresolved.",89)
    end("PLANNING STREAM    hbm/X288-M12-R3-HBM.gds    •    Database unit 1 nm")


def sources():
    start(12,"Reproduction   /   Decision gates","How to challenge these results","The companion ZIP keeps the R2 reference beside R3. Run these commands from hardware/m12-r3. All inputs for the portable audit are local.")
    rect(L,180,D,111,.09)
    for i,l in enumerate(("python3 -B -S audit.py","python3 -B -S audit.py --rtl","python3 -B audit.py --geometry","python3 -B -S physical/replay.py --platform ../../../x288-gt2n --fetch")):
        txt(L+13,204+i*22,l,9.8,"t",1)
    para(L,316,"The first command requires Python 3.11 or newer. The next two add Icarus and KLayout. Only the last line fetches external platform inputs. Place generated files outside the release folder to preserve its manifest.",size=10.35)
    head(385,"What would change the decision")
    for j,(a,b) in enumerate((("Physical implementation","Rebuild with authorized foundry rules, real macros and a power grid. Check multiple corners, extraction, voltage drop, electromigration, DRC and LVS."),("Memory integration","Obtain an approved bump map, PHY timing and power budgets. Route signal returns and vertical escape. Test the narrowest rim against tolerances."),("System performance","Run end-to-end inference and training on a working implementation. Record accuracy, energy at the wall and cost under matched workloads."))):
        y=411+j*59
        txt(L,y+4,a,10.6,"s")
        para(L,y+20,b,D,size=9.65,lead=12.8,limit=y+49)
    head(604,"Design records and upstream documentation")
    base="https://openroad.readthedocs.io/en/latest/main/src/"
    links=[("01   X288 M12 R3 source and evidence",rev),("02   Published R2 baseline","https://github.com/LuxuriantTech/X288/tree/m12-r2/hardware/m12-r2"),("03   GT2N academic platform, pinned revision","https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a"),("04   OpenROAD detailed placement",base+"dpl/README.html"),("05   OpenROAD timing repair",base+"rsz/README.html"),("06   OpenROAD detailed routing",base+"drt/README.html"),("07   OpenRCX extraction",base+"rcx/README.html")]
    for j,(title,url) in enumerate(links):
        y=634+j*21
        txt(L,y,title,9.6,"m")
        txt(R,y,"OPEN LINK   ↗",8.3,"t",align="right")
        line(L,y+6,R,y+6,.45,.65)
        c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
    end("X288   /   M12 R3     •     Research preview     •     No manufacturing authorization")


for page in (overview,request,latency,corepage,tilepage,crowd,routing,repairs,speed,memory,stream,sources):
    page()
c.save()
PDF.write_bytes(pdf_buffer.getvalue())
print(PDF.name,len(pdf_buffer.getvalue()))
