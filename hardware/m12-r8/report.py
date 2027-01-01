"""Build the monochrome M12 R8 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R8-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R8 SRAM arbitration and physical synthesis")
c.setSubject("A 256-core block with single-port SRAM, a placed hierarchy and an isolated routed bank")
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
    txt(R, 37, "M12   /   R8       02 JAN 2027", 8, "t", 0.15, "right")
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


def bars(y, items, ceiling, unit=""):
    for i, (name, value, label) in enumerate(items):
        yy = y + i * 27
        txt(L, yy+11, name, 9.5, "m", limit=132)
        rect(L+138, yy+1, 268, 12, .94)
        rect(L+138, yy+1, 268*value/ceiling, 12, .08 if i==len(items)-1 else .43)
        txt(R, yy+11, str(label)+unit, 9.45, "t", .06, "right", 96)



import gzip
import re
import xml.etree.ElementTree as ET

measure = read("sim/results.json")
opt = measure["eight"][1]
bank = read("physical/summary.json")
mapping = read("synthesis/results/summary.json")
compare = read("synthesis/comparison/summary.json")
assert opt["cycles"] == 1522 and mapping["modules"]["m12_math"] == 8
assert bank["logic"]["cells"] == 501 and bank["route"]["drt_markers"][-1] == 0


def cover():
    start(1,"Hardware research   /   Design review","A Transformer with arbitrated SRAM",
          "A complete forward pass on 256 simulated cores, with physical placement of the compute hierarchy and a separate routed test of one single-port bank.",24.5)
    rect(L,185,D,192,.075)
    txt(L+21,212,"M12 R8    /    FIRST INPUT THROUGH FINAL OUTPUT",9.7,"t",1)
    txt(L+21,286,"1,522",58,"b",1)
    txt(L+203,281,"simulation clocks",20,"m",1)
    txt(L+23,317,"Eight row engines    /    Overlapped weight loading    /    32 SRAMs",11.6,"m",1)
    txt(L+23,352,"ONE UNIT WITH THE SAME LOAD POLICY    /    4,446 CLOCKS",9.5,"t",1)
    metric(L,409,"Cycles saved","65.77%","Eight engines versus one")
    metric(L+177,409,"Mapped area change","+3.54%","Cells and SRAM footprints")
    metric(L+354,409,"SRAM traffic","13,184","Granted accesses per block")
    head(519,"What the measurements establish")
    para(L,551,"Every successful run stores the inputs, weights and intermediate results in synchronous memory models. The eight-unit design overlaps loading with execution. It accepts all 136 DOT2 beats on all 256 cores and matches the integer reference at every tensor boundary.")
    para(L,633,"Yosys mapped the complete hierarchy and OpenROAD placed it on IHP SG13G2 at 130 nm. The isolated bank completed detailed routing. The full block still requires a clock tree, a power grid, routing and timing extraction.")
    panel(709,"What remains unknown","No fabricated X288, 2 nm implementation, energy per token or model-level throughput is demonstrated. Simulation clocks have no verified conversion to elapsed silicon time.",64)
    end("Digital design review    /    2 January 2027    /    LuxuriantTech")


def architecture():
    start(2,"Architecture   /   Integration","Three clients share each bank",
          "The same storage path serves the two operand streams and the input loader. The controller tracks accepted requests separately in each bank and retries only unfinished work.")
    for j,(top,sub) in enumerate([("A   /   Activations","Read or write back"),("B   /   Operands","Read the second input"),("D   /   Loader","Scatter the input frame")]):
        x=L+177*j
        block(x,190,155,47,top,sub)
        arrow(x+77,237,x+77,266)
    block(L,266,D,50,"32 independent round-robin arbiters","One grant per bank per clock    /    One-cycle response ownership",True)
    for i in range(32):
        x=L+15.93*i
        arrow(x+7,316,x+7,343)
        rect(x,344,14.4,49,.92 if i%4 else .75,.16,.45)
        for k in range(4):line(x+2,355+k*9,x+12,355+k*9,.55,.3)
    txt(L+D/2,415,"32 × 512 words × 32 bits   /   64 KiB of macro capacity",11.2,"s",.05,"mid")
    arrow(L+127,426,L+127,452)
    arrow(L+381,426,L+381,452)
    block(L,452,246,56,"256 mixed cores","32 groups × 8 lanes   /   Signed DOT2",True)
    block(L+263,452,246,56,"Eight row engines","RMSNorm or causal softmax")
    line(L+122,508,L+122,526)
    line(L+387,508,L+387,526)
    line(L+122,526,L+387,526)
    arrow(L+254,526,L+254,549)
    block(L+68,549,373,47,"Result selection and writeback to A","Requantization, transpose of V, ReLU and residual adds")
    line(L+68,572,L-11,572)
    line(L-11,572,L-11,214)
    arrow(L-11,214,L,214)
    head(636,"What replaced the R7 register arrays")
    para(L,671,"Each bank uses an IHP 512 × 32 functional model. The design holds current operands, partial accumulations and active rows in registers. Intermediate tensors cross stage boundaries through SRAM. No reference tensor enters the RTL.")
    para(L,741,"The 32-bit output reads the final residual back from those same banks. A held output word remains stable until the consumer accepts it.",size=10.05)
    end("Figure 1    /    Functional data flow    /    rtl/m12_transformer.sv")


def layout():
    start(3,"Data movement   /   Storage","Where the tensors live",
          "A bank stores one adjacent pair of signed bytes per row, except for two 16-bit scores in a score word. The upper half of most words is unused. This favors simple addressing over density.")
    table(187,[107,176,112,114],[("Rows in bank","Contents","Words per bank","All banks"),
          ("0 to 3","Embedded input","4","128"),
          ("4 to 19","First RMSNorm, Q, K, V","16","512"),
          ("20 to 31","Scores, probabilities, context","12","384"),
          ("32 to 43","Projection, residual, RMSNorm","12","384"),
          ("44 to 59","Hidden and ReLU","16","512"),
          ("60 to 67","Down and final residual","8","256"),
          ("68 to 127","Reserved","60","0 used"),
          ("128 to 255","Six weight matrices","128","4,096"),
          ("256 to 511","Reserved","256","0 used")],h=22.5,left=(0,1))
    head(450,"196 occupied row addresses in a 512-row macro")
    for start_row,count,g in [(0,4,.5),(4,64,.28),(68,60,.94),(128,128,.065),(256,256,.94)]:
        rect(L+D*start_row/512,474,D*count/512,26,g,.5,.4)
    for start_row in (0,68,128,256,512):
        txt(L+D*start_row/512,518,start_row,8.7,"t",.1,"right" if start_row==512 else "left")
    two(555,("Capacity and payload","6,272 addressable words occupy 24.5 KiB, or 38.28% of the available rows. Useful tensor bytes occupy less because most pairs use 16 of 32 bits."),
        ("Input traffic","The 32-bit stream carries 64 activation words and 1,024 weight words. Each packed weight fits a signed nibble and expands to a signed byte at load time."))
    panel(683,"Why write V differently?","A projection normally writes a pair of adjacent output channels. V instead stores a pair of tokens for one channel. The writeback network performs this transpose, so the context reduction reads exactly the pair it needs.",84)
    end("Physical row map    /    rtl/m12_dma.sv    +    sim/run.py")


def arbiter():
    start(4,"Arbitration   /   Grant trace","Three requests at clock 160",
          "Bank 16 sees two operand reads and an incoming write on the same rising edge. Its recorded priority gives B the first grant. D and A finish on consecutive edges.")
    table(190,[74,118,116,118,83],[("Clock","A request","B request","D request","Grant"),
         (160,"Read 4","Read 128","Write 139","B"),
         (161,"Read 4","Idle","Write 139","D"),
         (162,"Read 4","Idle","Idle","A")],h=28,emph=(1,),left=(0,1,2,3))
    head(342,"What the other 31 banks did")
    raw=gzip.decompress((ROOT/"sim/eight.txt.gz").read_bytes()).decode().split("BEGIN 1 1")[1].split("BEGIN")[0]
    trace={int(q[1]):list(map(lambda x:int(x,16),q[6:])) for q in
           (v.split() for v in raw.splitlines() if v.startswith("BUS "))}
    for b in range(32):
        if b%4==0:
            txt(L+46+14.4*b,383,str(b),8,"t",.1,"mid")
    for j,t in enumerate((160,161,162)):
        labels=trace[t]
        txt(L,410+j*24,str(t),9.5,"t")
        for b in range(32):
            active=sum((q>>b)&1 for q in labels[:3])
            grant=next((i for i,q in enumerate(labels[3:]) if (q>>b)&1),None)
            g=[1,.85,.39,.07][active]
            x=L+39+14.4*b
            rect(x,395+j*24,13.4,19,g,.65,.3)
            txt(x+6.7,408+j*24,"·" if grant is None else "ABD"[grant],8.4,"t",.1 if active<2 else 1,"mid")
    txt(L,488,"Letter = selected client. Darker cells indicate more requests. Dots mark idle banks.",9.2,"m")
    two(535,("A bounded wait","A client can lose twice while holding a request. Each grant advances the local priority. The policy survives idle clocks and begins again at A after reset."),
        ("Overlapped run","2,088 bank-clocks had two requests and 130 had three. Together these cause 2,348 deferred requests. A conflict at one bank leaves the other banks free."))
    panel(681,"Controlled saturation test","With all three requests continuously pending for 3,072 cycles, round robin granted 1,024 to each. Fixed priority granted all 3,072 to A. This test isolates fairness from workload timing.",81)
    end("Figure 2    /    Selected records from sim/eight.txt.gz    /    Zero-based bank indices")


def compute():
    start(5,"Compute   /   Datapath","A complete causal decoder block",
          "Eight embedded tokens pass through two pre-normalized residual branches. Four heads share the same 256-core array. The hidden layer expands from 32 to 64 channels.")
    for i,(label,sub) in enumerate([("Input X","8 × 32"),("RMSNorm","Eight rows"),("Q, K, V","32 × 32 each")]):
        x=L+177*i
        block(x,183,155,47,label,sub,i==2)
        if i<2: arrow(x+155,206,x+177,206)
    for i,(label,sub) in enumerate([("Context","P × V"),("Causal softmax","Mask future keys"),("Scores","Four heads, width 8")]):
        x=L+177*i
        block(x,269,155,47,label,sub,i!=1)
        if i<2: arrow(x+177,292,x+155,292)
    arrow(L+431,230,L+431,269)
    arrow(L+77,316,L+77,355)
    for i,(label,sub) in enumerate([("Projection","32 channels"),("First residual","Add X"),("RMSNorm","Eight rows")]):
        x=L+177*i
        block(x,355,155,47,label,sub,i==0)
        if i<2: arrow(x+155,378,x+177,378)
    line(L,207,L-12,207)
    line(L-12,207,L-12,336)
    line(L-12,336,L+254,336)
    arrow(L+254,336,L+254,355)
    for i,(label,sub) in enumerate([("Final residual","Add first residual"),("Down projection","64 to 32 channels"),("Hidden + ReLU","Two groups of 32")]):
        x=L+177*i
        block(x,441,155,47,label,sub,i==1)
        if i<2: arrow(x+177,464,x+155,464)
    arrow(L+431,402,L+431,441)
    line(L+254,402,L+254,421)
    line(L+254,421,L+77,421)
    arrow(L+77,421,L+77,441)
    head(531,"Nine vector reductions")
    para(L,564,"Each of Q, K, V, the output projection and the two hidden halves takes 16 DOT2 beats. Scores and context take four each. The final projection takes 32. In total the array accepts 136 beats across all 256 lanes, or 69,632 signed byte products.")
    para(L,635,"Each core accumulates into 32 bits. Dedicated quantizers round the results and convert them to the destination scale. The matrix products exercise signed DOT2. The inherited BF16 logic remains present in the mapped hierarchy.")
    panel(709,"What entered the simulator","The bench sends only a packed input frame and control signals. A software model computes expected values for checking after the run. The RTL receives no intermediate answers.",63)
    end("Figure 3    /    Operations in execution order    /    reference/block.py")


def rowunits():
    start(6,"Compute   /   Nonlinear operations","Why eight row engines help",
          "RMSNorm operates on 32 signed bytes. Causal softmax receives eight signed scores and a query index. Each row engine can execute either operation.")
    table(190,[160,111,113,125],[("Row operation","Input bits","Clocks to valid","Issue interval"),
          ("RMSNorm",256,70,72),("Masked softmax",128,48,50)],h=27)
    head(313,"Time assigned to row phases")
    table(338,[167,105,116,121],[("Overlapped schedule","One unit","Eight units","Saved clocks"),
        ("First normalization",777,159,618),("Probabilities","2,112",289,"1,823"),
        ("Second normalization",704,95,609),("Combined","3,593",543,"3,050")],h=25,emph=(4,))
    para(L,494,"The first phase includes the wait for input X. The others include row assembly, arithmetic, availability of memory ports and writeback. The 3,050 clocks saved here become 2,924 clocks saved overall because the rest of the block encounters a different loading schedule.")
    two(588,("From rows to groups","Eight engines handle all token rows in a single normalization group. The 32 query and head combinations become four softmax groups, one per head."),
        ("Numerical contract","A future key has zero probability. Visible entries round independently on a scale of 127. Final residuals use signed bytes, clipped to the range −127 through 127."))
    panel(699,"Standalone verification","2,595 rows completed, including extreme and synthetic inputs. A further 120 requests were deliberately cancelled. The bench held responses for 10,377 clocks while checking stability.",69)
    end("Arithmetic evidence    /    math/README.md    +    math/results.json")


def results():
    start(7,"Results   /   Latency","Loading and compute overlap",
          "All five profiles use seed 288, the same weights and the same output scale. The elapsed clock count includes input, SRAM access, computation, writeback and output acceptance.")
    rows=[measure["one"][0],measure["one"][1],measure["eight"][0],measure["eight"][6],opt]
    labels=["One, serial","One, overlap","Eight, serial","Eight, stalled","Eight, overlap"]
    bars(185,[(x,y["cycles"],f'{y["cycles"]:,}') for x,y in zip(labels,rows)],5398," clocks")
    head(358,"Where the transfer time goes")
    table(383,[128,103,103,90,85],[("Profile","Last input write","Overlap clocks","Stalls","Total")]+
          [(name,f'{r["ports"]["last_write"]:,}',r["ports"]["shared"],r["output_stalls"],f'{r["cycles"]:,}')
           for name,r in zip(labels,rows)],h=24,emph=(5,),size=9.25)
    para(L,559,"An overlap clock has both a loader grant and at least one other grant on different banks. Contention delays the last input write by 112 clocks in the eight-engine run, yet completing useful work during loading cuts 796 clocks from end-to-end time.")
    para(L,628,"The stalled case removes one in seven source opportunities when a word is not already held. The sink also blocks two clocks out of five. The run takes 1,633 clocks and returns identical output.")
    panel(706,"Comparing with R7","R7 recorded 1,161 clocks with behavioral storage and parallel side logic. R8 takes 361 more, or 31.09%. Both storage and compute changed. The difference cannot be attributed to SRAM alone.",67)
    end("Clock definition    /    First accepted word through last accepted result, inclusive")


def checks():
    start(8,"Verification   /   Transactions","What the traces prove",
          "The checker reconstructs each bank independently, enforces round-robin grant order and compares every read response and write payload with the expected memory image.")
    table(187,[172,105,93,139],[("Successful job","Reads","Writes","Purpose"),
          ("Input loader",0,"4,224","X and six matrices"),
          ("Client A","2,304","2,048","Features and results"),
          ("Client B","4,608",0,"Second operand"),
          ("Total","6,912","6,272","13,184 accesses")],h=25,emph=(4,),left=(0,3))
    head(352,"Thirteen integrated tests")
    table(377,[173,62,274],[("Fixture family","Runs","Checks"),
          ("One row engine",2,"Single-seed serial and overlapped controls"),
          ("Eight engines, three seeds",6,"Matched serial and overlapped outputs"),
          ("Input and output delays",1,"Retry, stable data and final marker"),
          ("Suffix and saturation",2,"Causal prefix and signed extrema"),
          ("Early end and recovery",2,"Rejected frame, reset and valid all-zero block")],h=23,left=(0,2),size=9.2)
    para(L,548,"The malformed frame ends at word 631. It raises a fault at clock 692 and emits no output. Reset cancels partial work. An all-zero frame then returns 64 valid words. Prior memory writes are never treated as belonging to the next job.")
    para(L,620,"The 12 successful jobs account for 158,208 granted accesses. Their 49,152 intermediate and final tensor entries match the integer reference. These counts exclude the deliberately aborted job.")
    panel(701,"Repeatability","The complete traces from Icarus Verilog 13 on Windows and Linux agree. Six corruption tests target input writes, stage writes, reads, grants, final data and reduction counts.",67)
    end("Verification    /    sim/run.py    +    sim/eight.txt.gz    +    sim/one.txt.gz")


def mapping():
    start(9,"Physical synthesis   /   Hierarchy","The cost of parallel row execution",
          "Yosys mapped the same full design twice using IHP SG13G2 at 130 nm. The comparison changes the row-engine configuration. SRAM counts and the 256-core array stay fixed.")
    a,b=compare["PARALLEL_0"],compare["PARALLEL_1"]
    table(184,[186,114,106,103],[("Hierarchy","One unit","Eight units","Change"),
          ("Standard cells","1,789,395","1,869,248","+79,853"),
          ("Flip-flops included","201,994","208,217","+6,223"),
          ("SRAM macros",32,32,0),
          ("Standard cells, mm²","23.9534","24.8910","+0.9376"),
          ("SRAM footprints, mm²","2.5510","2.5510","0"),
          ("Combined, mm²","26.5044","27.4420","+0.9376")],h=25,emph=(6,))
    head(400,"Area and clocks answer different questions")
    metric(L,432,"Mapped area","+3.54%","Whole-design change")
    metric(L+177,432,"Elapsed clocks","−65.77%","Both with overlapping input")
    metric(L+354,432,"Added SRAMs","0","32 in each configuration")
    para(L,544,"Cell area comes from the Liberty library. Each single-port macro contributes its LEF footprint. A hierarchical sum counts each instantiated submodule, including all 256 copies of the mixed core, the 64 quantizers and the loader.")
    para(L,618,"The change includes extra row registers, distribution, control and remapping of shared logic. These two mappings cannot isolate the area of one additional engine. The sum excludes whitespace, physical routing and later timing repair.")
    panel(704,"Technology boundary","The 130 nm study supplies a reproducible mapping target. The measured areas and delays cannot be scaled to 2 nm by a feature-size ratio.",64)
    end("Synthesis    /    synthesis/results/summary.json    +    synthesis/comparison/summary.json")


def placement():
    start(10,"Physical synthesis   /   Placement","A 16-row physical hierarchy",
          "OpenROAD placed a core master, then reused its physical abstract 256 times. Each row has eight cores on either side of two SRAMs. The view uses coordinates from the placed design.")
    root=ET.parse(ROOT/"synthesis/results/floorplan.svg").getroot()
    sc=369/9100.8
    x0=L+(D-369)/2
    y0=181+8096.76*sc
    rect(x0,181,369,8096.76*sc,.99,.25,.6)
    for t in root.iter():
        e=t.attrib
        if t.tag.endswith("}rect") and e.get("width") in ("453.12","416.64"):
            x,y,w,h=[float(e[v]) for v in ("x","y","width","height")]
            rect(x0+x*sc,y0-(y+h)*sc,w*sc,h*sc,.83 if w>440 else .04,.23,.22)
        elif t.tag.endswith("}path"):
            color=int(e["fill"][1:3],16)/255
            path=c.beginPath()
            for xx,yy in re.findall(r"M(\d+) (\d+)h20v20h-20z",e["d"]):
                path.rect(x0+int(xx)*sc,H-y0+int(yy)*sc,20*sc,20*sc)
            c.setFillGray(color)
            c.drawPath(path,fill=1,stroke=0)
    txt(L+D/2,531,"9.1008 × 8.09676 mm     /     73.687 mm² outline",10.2,"s",.06,"mid")
    para(L,559,"Large squares represent the 256 placed core abstracts. The black central blocks are the 32 SRAMs. Smaller marks show density of the 243,904 remaining cells in 20 µm bins.",size=10.4)
    two(628,("Inside one tile","The separately placed master has 6,349 cells and 84 pins in 453.12 × 453.60 µm. Its row utilization is 47.7%. The abstract carries no timing arcs."),
        ("At the top level","244,192 components and 75 boundary pins were placed. Including whole tile footprints, 57.730 mm² is occupied. Top-level utilization is 80.5% of the core area."))
    txt(L,748,"Placement passed the tool’s geometric checks. Full-block routability remains open.",10.7,"s",limit=D)
    end("Figure 4    /    synthesis/results/top.def.gz    +    core.def.gz    /    Unrouted")


def bank_view():
    start(11,"Physical synthesis   /   One routed bank","From arbitration to routed metal",
          "This isolated implementation connects one 2 KiB SRAM to its three-client arbiter. The drawing uses the routed DEF. It is a separate implementation of the bank used in the block.")
    source=gzip.decompress((ROOT/"physical/evidence/routed.def.gz").read_bytes()).decode()
    data=source.split("\nNETS ",1)[1]
    sc=0.795
    x0=L+(D-540*sc)/2
    y0=184+355*sc
    rect(x0,184,540*sc,355*sc,1,.15,.65)
    rect(x0+61.44*sc,y0-303.78*sc,416.64*sc,191.34*sc,.91,.2,.7)
    for text,gray,width in [(data,.17,.27),(source.split("\nSPECIALNETS ",1)[1].split("END SPECIALNETS")[0],.52,.68)]:
        path=c.beginPath()
        segments=0
        for match in re.finditer(r"\( (\d+) (\d+) \) \( (\*|\d+) (\*|\d+) \)",text):
            a,b,u,v=match.groups()
            u=a if u=="*" else u
            v=b if v=="*" else v
            if (a,b)==(u,v):continue
            path.moveTo(x0+int(a)/1000*sc,H-y0+int(b)/1000*sc)
            path.lineTo(x0+int(u)/1000*sc,H-y0+int(v)/1000*sc)
            segments+=1
        assert segments>75
        c.setStrokeGray(gray)
        c.setLineWidth(width)
        c.drawPath(path,stroke=1,fill=0)
    rect(L+D/2-70,292,140,38,1,.2,.6)
    txt(L+D/2,308,"512 × 32 SRAM",10.3,"s",.08,"mid")
    txt(L+D/2,321,"416.64 × 191.34 µm",8.6,"r",.1,"mid")
    txt(L+D/2,492,"Selected signal and supply segments    /    540 × 355 µm die box",9.6,"s",.12,"mid")
    metric(L,525,"Standard cells","501","Post-routing count")
    metric(L+177,525,"Signal nets","664","Two supplies tracked separately")
    metric(L+354,525,"Routing vias","2,601","Final router summary")
    para(L,635,"Clock synthesis serves six flip-flops and one SRAM. Hold repair adds 83 delay cells. The router reports 28,946 µm of wire and a final marker count of zero. It skipped unsupported enclosure rules on multiple layers.")
    panel(707,"Physical boundary","The isolated GDS includes real IHP library masters. This diagram omits detailed layer widths and vias. A clean router log on supported rules cannot establish foundry approval.",63)
    end("Figure 5    /    physical/evidence/routed.def.gz    +    m12_bank.gds.gz")


def timing():
    start(12,"Timing   /   Isolated bank","The smallest hold margin is 61 ps",
          "OpenRCX extracted the routed bank. The analysis used a 10 ns clock, propagated clock delays and three library cases. These margins do not apply to the full 256-core block.")
    table(190,[157,84,86,91,91],[("Case","Voltage","Logic °C","Setup ns","Hold ns"),
             ("Typical","1.20 V","25","+3.74886","+0.16986"),
             ("Slow","1.08 V","125","+0.78202","+0.06092"),
             ("Fast","1.32 V","−40","+5.45262","+0.10762")],h=25,emph=(2,))
    para(L,322,"The fast case uses SRAM data at −55 °C. All three use a common nominal RC network without variation derates. The smallest hold slack depends on the specified arrival time for write data. Setup is limited by the SRAM read path.")
    head(408,"Cross-checks on the routed bank")
    table(433,[179,330],[("Evidence","Observed result"),
        ("Functional gate simulation","16,721 clocks, 10,007 reads and 6,336 writes"),
        ("Signal connectivity","188 SRAM endpoints matched between DEF and Verilog"),
        ("Upper-metal supply access","104 of 104 SRAM strips connected to the expected rail"),
        ("Supply vias","648 Via4 arrays containing 11,664 cuts"),
        ("Router markers by iteration","280, 109, 151, 2, 2, 0")],h=23,left=(0,1),size=9.4)
    para(L,610,"The gate replay checks Boolean behavior without delay annotation. The independent layout probe checks upper-metal connectivity. It does not check transistor-level LVS, voltage drop or electromigration.")
    panel(692,"No full-block frequency claim","The top hierarchy still lacks a complete supply network, routed clock tree, interconnect extraction and timed core abstracts. A 10 ns bank target cannot set its operating clock.",76)
    end("Timing records    /    physical/evidence/routed-{typ,slow,fast}.rpt    /    One bank")


def replay():
    start(13,"Reproduction   /   Local checks","Replaying the measurements",
          "Extract the standalone ZIP or enter hardware/m12-r8 in the tagged repository. Use Python 3.11 or later. Preserve LF endings on checkout. Offline checks use the standard library.")
    for j,(label,cmd,info) in enumerate([
        ("01   Inspect the archived evidence","python -B -S audit.py","Check the manifest, arbiters, arithmetic, input and output data, compressed transaction logs, physical records, mapped area, placement geometry and offline exports."),
        ("02   Simulate representative cases","python -B -S audit.py --rtl","Put Icarus Verilog 13 on PATH. The short run executes both component suites and five blocks covering serial input, overlap, stalls, a bad frame and reset recovery."),
        ("03   Run the complete test suite","python -B -S audit.py --full","Recompile both hardware configurations. Replay all 13 integrated cases and compare the resulting events against the archive. Temporary traces are checked before removal."),
        ("04   Inspect a specific conflict","Explore-M12-R8.html","Choose the first profile and select clock 160, bank 16. The viewer shows requests from all three clients. Advance one clock at a time to see the pending requests retire.")]):
        y=193+j*127
        txt(L,y,label,12.4,"s")
        rect(L,y+13,D,31,.928)
        txt(L+12,y+33,cmd,10.5,"t")
        para(L,y+65,info,size=10,lead=14.1,limit=y+100)
    panel(697,"Rebuilding physical artifacts","The standard audit validates records. To regenerate mapped netlists, placement or the bank GDS, follow synthesis/README.md and physical/README.md with the listed libraries and tool versions.",72)
    end("Local entry point    /    audit.py    +    SHA256SUMS")


def sources():
    start(14,"Evidence   /   Release","What remains before chip validation",
          "The next experiment must close the gap between a placed compute hierarchy and a routed, timed implementation. Each step needs its own measurable acceptance test.")
    table(190,[164,345],[("Next step","Evidence needed"),
         ("Route the repeated core","Detailed routes, extraction and a characterized timing model"),
         ("Distribute clock and power","Supply connectivity, voltage drop, skew and hold repair"),
         ("Route the full block","Congestion, antenna, timing and full design-rule reports"),
         ("Assess real workloads","Trained weights, sequence scaling, accuracy and energy")],h=26,left=(0,1),size=9.2)
    para(L,354,"The current experiments use synthetic coefficients and eight input tokens. A complete forward block is only one part of a language model. Training, long contexts and accelerator comparisons require separate tests.")
    head(439,"Source files and libraries")
    base="https://github.com/LuxuriantTech/X288"
    tree=base+"/tree/m12-r8/hardware/m12-r8"
    for j,(name,desc,url) in enumerate([
        ("R8 release","Report, complete archive, offline explorer, CSV and checksums",base+"/releases/tag/m12-r8"),
        ("R8 controller","Input scatter, quantization and full Transformer RTL",tree+"/rtl"),
        ("Simulation","Transaction captures and independent address checker",tree+"/sim"),
        ("Full placement","Mapped cell counts, reference tile and top-level DEF",tree+"/synthesis"),
        ("Bank layout","Extraction, geometry checks, gate replay and routed GDS",tree+"/physical"),
        ("R7 reference","Integer numerical reference and the preceding register design",base+"/tree/m12-r7/hardware/m12-r7"),
        ("IHP Open PDK","SG13G2 at revision e73adb4, including SRAM and cell masters","https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26"),
        ("Icarus Verilog","Event-driven simulation at revision dfeee90","https://github.com/steveicarus/iverilog/tree/dfeee909ed9f20b4870dd93423156c0170c0e1ff")]):
        y=469+25*j
        txt(L,y,name,9.6,"s",limit=116)
        line(L,y+2,L+fm.stringWidth(name,"s",9.6),y+2,.45)
        txt(L+123,y,desc,9.55,"r",limit=D-123)
        c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
    panel(687,"Distribution","Original X288 software and RTL use Apache-2.0. NOTICE covers the IHP models and embedded layout masters. IBM Plex is distributed under the SIL Open Font License.",75)
    end("X288   /   M12 R8    /    Hardware research prerelease    /    LuxuriantTech")


if __name__ == "__main__":
    for render in (cover,architecture,layout,arbiter,compute,rowunits,results,checks,mapping,
                   placement,bank_view,timing,replay,sources):
        render()
    c.save()
    PDF.write_bytes(pdf_buffer.getvalue())
