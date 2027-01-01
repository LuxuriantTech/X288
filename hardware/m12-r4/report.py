"""Build the monochrome M12 R4 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R4-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R4 concurrent inference and training")
c.setSubject("Four mixed cores with a shared SRAM and a two-stream dispatcher")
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
    txt(R, 37, "M12   /   R4       01 JAN 2027", 8, "t", 0.15, "right")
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



import viewer, statistics
runs=read("tests/results.json")
r=runs["results"]
hw,ser=r["hw0_parallel"],r["hw0_serial"]
physics=read("physical/results.json")
maps=read("physical/density.json")
study=read("workload/results.json")
digits=viewer.glyphs()
rev="https://github.com/LuxuriantTech/X288/tree/m12-r4/hardware/m12-r4/"
def sign(n):return f"{n:+.3f}".replace("-","−")
def integer(n):return f"{n:,}"
def pair(n):return sign(n["setup_ps"])+" / "+sign(n["hold_ps"])


def opening():
    start(1,"Hardware review   /   Concurrent work","X288 M12 R4","Four mixed-precision cores share one banked memory. A two-stream hardware dispatcher schedules a training run and an independent inference job.")
    rect(L,180,D,119,.075)
    txt(L+15,205,"MAIN RESULT     /     CYCLE-ACCURATE RTL SIMULATION",9,"t",1)
    txt(L+15,240,"The pair finishes 805 cycles earlier.",23.8,"b",1,limit=D-27)
    txt(L+15,272,"Training itself finishes 8,521 cycles later.",15,"m",1)
    metric(L,331,"Serial execution","24,356","Cycles with training first")
    metric(L+177,331,"Concurrent execution","23,551","Cycles with both streams")
    metric(L+354,331,"Total cycle saving","3.31%","Same work and hardware",155)
    head(438,"What the simulated hardware completed")
    table(460,[151,165,193],[["Workload","Input and scope","Observed result"],
        ["Full-batch training","16 examples, 25 parameters","Loss fell from 1.290 to 0.092"],
        ["Independent inference","60 noisy synthetic digits","58 classified correctly"],
        ["Concurrent arithmetic","11,868 BF16 and 10,800 DOT2","888 common issue cycles"],
        ["Output verification","4,029 stores per run","All matched bit for bit"]],26,left=(0,1,2),size=9.15)
    para(L,620,"The 805-cycle saving covers resident computation and descriptor admission. It excludes loading the memory and reading results back. It says nothing about wall power or latency on a manufactured chip.",size=10.4)
    panel(693,"Scope of R4","The shared SRAM holds 16 KiB plus parity. Physical design stops at its pins. The earlier 576 GB HBM proposal is a separate package study. Neither the memory macros nor a full GPU have been fabricated.",78)
    end("READING GUIDE    02–03  Design    04–05  Networks    06–08  Traces    09–12  Validation")


def architecture():
    start(2,"Architecture   /   Command to memory","Four cores, sixteen contexts","Each stream presents an 80-bit descriptor. A stage boundary stops later work from that stream until all earlier results retire. The other stream can continue.")
    for j,(a,b) in enumerate((("Training stream","Forward, backward and update"),("Inference stream","Frozen classifier weights"))):
        x=L+266*j;block(x,182,243,40,a,b)
        arrow(x+121,222,x+121,244)
    block(L,244,D,43,"Two input buffers and independent stage barriers","Round-robin core selection   /   preferred contexts   /   borrowing when available",True)
    for i in range(4):
        x=L+132*i
        arrow(x+56.5,287,x+56.5,308)
        block(x,308,113,41,"Core "+str(i),"4 descriptor slots")
        arrow(x+56.5,349,x+56.5,367)
        block(x,367,113,41,"BF16  /  DOT2","4 local words")
        arrow(x+56.5,408,x+56.5,428)
    block(L,428,D,43,"Five request ports and four independent bank arbiters","One port per core and a host port for preload and inspection",True)
    for i in range(4):
        x=L+132*i
        arrow(x+56.5,471,x+56.5,493)
        block(x,493,113,41,"Bank "+str(i),"1,024 × 33 bits")
    two(573,("Sharing a core","Contexts 0–2 prefer training. Context 3 prefers inference. Both streams can use idle slots outside their preferred set. A contested free slot rotates priority."),("Executing a descriptor","A slot loads a seed, reads two operands per term, issues ordered arithmetic and stores one result. Each core handles at most one outstanding SRAM transaction."))
    panel(694,"Data dependence","The two networks use disjoint word ranges. Within training, layers exchange data through the same memory. The concurrent run records 12,462 reads of words most recently written by another core.",77)
    end("RTL    dispatch/m12_dispatch.v    •    rtl/m12_cluster.v    •    rtl/m12_quad.v")


def storage():
    start(3,"Storage   /   Contention and faults","Inside the shared SRAM","Four banks each accept one read or write per cycle. A word contains 32 data bits and one even-parity bit. The model stores 16 KiB of payload and 512 bytes of parity.")
    head(187,"Word address space")
    for j,(title,addr) in enumerate((("Training","0–2,047"),("Inference","2,048–4,095"))):
        block(L+j*(D/2),208,D/2,50,title,addr+"   /   8 KiB",j==0)
    txt(L,276,"Reservations separate ownership. Both address ranges use all four banks.",9.2,"m")
    table(307,[169,170,170],[["Bank map","Low bits","XOR spread"],["Select bank","address[1:0]","address[1:0] XOR [3:2]"],
        ["Row in bank","address[11:2]","address[11:2]"],["Accepted test transfers","33,664","33,653"],
        ["Single-bit faults detected","8 / 8","8 / 8"],["Two-bit faults missed","4 / 4","4 / 4"]],24,emph=(5,))
    two(492,("Fairness under pressure","With five continuously eligible ports targeting one bank, 200 grants split 40 per port. Each port waited behind at most four others. A blocked reply can make its port ineligible."),("Commit before acknowledgement","A write takes effect at its request edge. Reset or an injected error after that edge can discard the acknowledgement without undoing the data. A retry must account for that."))
    head(610,"Main hardware run")
    para(L,641,"The two streams generated 46,996 reads and 4,029 writes. The four ports accumulated 19,132 blocked request cycles, including simultaneous stalls. All four banks transferred together in 821 cycles.",size=10.35)
    panel(704,"Integrity limit","Parity catches an odd number of changed bits. It does not repair errors or protect against every multiple-bit corruption. No ECC decoder is present.",67)
    end("STORAGE    memory/results.json    •    rtl/m12_sram.v    •    verification/results.json")


def training():
    start(4,"Training   /   Forward and backward passes","Updating all 25 parameters","A 2–6–1 ReLU network learns the sign of a two-input XOR task. All sixteen examples are used for each update. The measured accuracy covers the training set only.")
    head(190,"Loss after each full-batch update")
    x=L+35;y=216;w=D-47;h=153
    data=runs["outputs"]["training"]
    for v in (0,.4,.8,1.2):
        vpos=y+h-v*h/1.35
        line(x,vpos,x+w,vpos,.5,.75)
        txt(x-7,vpos+3,f"{v:.1f}",8.3,"t",.25,"right")
    for i,a in enumerate(data):
        u=x+i*w/12;v=y+h-a["loss"]*h/1.35
        if i:line(px,py,u,v,1.3,0)
        rect(u-2.1,v-2.1,4.2,4.2,0)
        if i in (0,5,12):txt(u+(10 if i!=12 else -6),v-10,f'{a["loss"]:.3f}',9.6,"s",align="right" if i==12 else "left")
        if i%2==0:txt(u,y+h+16,i,8.5,"t",align="mid")
        px,py=u,v
    txt(L,408,"Half the mean squared residual. Step zero is the initial network.",9.1,"m")
    table(435,[98,86,118,103,104],[["SGD step","Correct","BF16 path loss","FP32 loss","Max score gap"]]+
        [[str(a["step"]),str(a["bf16"]["correct"])+" / 16",f'{a["bf16"]["loss"]:.6f}',f'{a["fp32"]["loss"]:.6f}',f'{a["max_abs_score_gap"]:.6f}']
         for a in study["training"]["curve"] if a["step"] in (0,1,5,12)],23,emph=(4,))
    para(L,576,"Each of twelve steps computes the hidden activations, scores, residuals, gated derivatives and both gradient sums. It subtracts 0.25 / 16 times the gradient sum from each weight and bias. The host supplies no gradients, intermediate activations or updated parameters.",size=10.2)
    para(L,646,"Operands round to BF16, products accumulate in FP32, and the final words stay in SRAM. Independent central differences check all 25 initial gradients. The largest final parameter gap versus the FP32 reference is 0.000638.",size=10.2)
    panel(708,"Interpretation","Every parameter changes. The seed and learning rate were chosen during fixture development. This experiment provides no held-out accuracy estimate for the trained network.",64)
    end("TRAINING    workload/program.py    •    workload/audit.py    •    tests/results.json")


def glyph(x,y,values,step):
    for i,v in enumerate(values):
        rect(x+(i%5)*step,y+(i//5)*step,step+.1,step+.1,max(.02,min(.98,.5-v/245)))
    rect(x,y,step*5,step*7,None,.2,.6)


def inference():
    start(5,"Inference   /   Signed dot products","Reading the two mistakes","An independent classifier scores each image against ten frozen templates. Each class contributes six perturbed images. This synthetic test measures execution on a small, fixed fixture.")
    metric(L,185,"Correct predictions","58 / 60","No ties in the highest scores")
    metric(L+177,185,"Class scores","600","18 packed terms per score")
    metric(L+354,185,"Signed products","21,600","Includes 600 padding products",155)
    head(290,"Observed input and winning class")
    for j,k in enumerate((14,49)):
        pix,target,logits=digits[k]
        guess=logits.index(max(logits))
        y=321+j*132
        glyph(L,y,pix,14)
        txt(L+90,y+11,f"Sample {k}    /    target {target}, predicted {guess}",12,"s")
        mx=max(logits)
        for t,label in enumerate(("Winner","Target")):
            v=logits[guess if not t else target]
            txt(L+90,y+39+t*26,label,9.5,"m")
            rect(L+152,y+29+t*26,275,12,.91)
            rect(L+152,y+29+t*26,275*v/mx,12,.1 if not t else .48)
            txt(R,y+39+t*26,integer(v),9.2,"t",align="right")
        txt(L+90,y+92,"Score difference   "+integer(mx-logits[target]),9,"t")
        line(L,y+112,R,y+112,.5,.65)
    para(L,593,"The memory stores each signed score as a 32-bit word. The offline checker chooses the maximum score after readback. The CPU reference and the hardware trace agree on all scores, including the two incorrect decisions.",size=10.5)
    panel(684,"What this checks","Each 5 × 7 image has two to seven flipped pixel signs and varying magnitudes. These are generated examples. The classifier is separate from the network being trained and never reads its evolving parameters.",87)
    end("INFERENCE    workload/trace_map.json    •    Explore-M12-R4.html shows all 60 inputs")


def timelines():
    start(6,"Execution   /   Two live streams","When do the cores overlap?","The trace records each arithmetic issue. The two jobs share many cycles in memory, but actual BF16 and DOT2 operations start together in only 888 cycles.")
    data=[viewer.sample("hw0_"+key,runs) for key in ("serial","parallel")]
    for j,key in enumerate(("Serial    /    training first","Concurrent    /    both streams ready")):
        y=189+j*173
        d=data[j]
        txt(L,y,key,11.4,"s")
        txt(R,y,integer(d["cycles"])+" cycles",9.6,"t",align="right")
        dx=(D-76)/160
        for z,(title,scale) in enumerate((("BF16",220),("DOT2",220),("Both",40))):
            a=y+48+37*z
            txt(L,a-8,title,9,"t")
            line(L+76,a,R,a,.5,.5)
            mx=max(b[z] for b in d["bins"])
            maxv=max(scale,max(b[z] for v in data for b in v["bins"]))
            for i,b in enumerate(d["bins"]):
                h=28*b[z]/maxv
                if h:rect(L+76+i*dx,a-h,dx+.05,h,.07 if z!=1 else .43)
        for t in (0,40,80,120,160):
            x=L+76+dx*t
            txt(x,y+136,integer(round(d["cycles"]*t/160)),7.7,"t",.27,("left" if t==0 else "right" if t==160 else "mid"))
    para(L,517,"Each run spans 160 equal fractions of its own duration. The first two tracks count instructions per bin. The third counts cycles in which both operators issue. Each track uses the same scale across runs.",size=9.7,lead=13.7)
    head(584,"A single clock event    /    cycle 27")
    table(604,[95,132,282],[["Requester","Arithmetic issue","Concurrent memory traffic"],
        ["Core 0","DOT2 in slot 3","Slot 0 reads word 1 from bank 1."],
        ["Core 1","BF16 in slot 1","Slot 0 reads word 68 from bank 0."],
        ["Core 2","None","Slot 2 waits for word 3,236 in the same bank."]],22,left=(0,1,2))
    para(L,721,"The ports make independent progress. Across the run, 19,132 individual port requests wait a cycle. Several can wait at once, so this count cannot be subtracted from the elapsed time.",size=10.4)
    end("TRACE    tests/traces/hw0_parallel.txt.gz    •    A = issue    R = read    S = stall")


def schedules():
    start(7,"Policy study   /   Direct command interface","A fixed split wastes capacity","First, a testbench drives all sixteen lanes directly. This screening experiment separates grouping, work borrowing and bank selection before testing a hardware dispatcher.",25)
    labels=("One context per core","2 + 2 cores in sequence","2 + 2 cores in parallel","All cores in sequence","2 + 2 cores, lend slots","3 + 1 cores, lend slots","2 + 2 slots per core, lend","3 + 1 slots per core, lend")
    keys=("single_context","serial_reserved","parallel_reserved","serial_all","borrow_2_2","borrow_3_1","striped_2_2","striped_3_1")
    rows1=[["Assignment","Low bits","XOR map","Train end¹","Infer end¹"]]
    for name,key in zip(labels,keys):
        a,b=r["low_"+key],r["xor_"+key]
        rows1.append([name,*map(integer,(a["cycles"],b["cycles"],*a["finished"]))])
    table(181,[182,78,78,86,85],rows1,25,(4,8))
    txt(L,424,"¹ Completion cycles for low-bit banking. All numbers include stalls and stream barriers.",9.35,"r",.22)
    head(466,"Why a second interface matters")
    two(501,("Fixed ownership","With two cores each, training lasts 27,332 cycles. Inference finishes at 18,584, but training cannot occupy the freed cores. The pair loses to a 24,774-cycle all-core serial run."),
        ("Preferred ownership","Letting each core lend its idle slots lowers the best low-bit time to 23,240 cycles. XOR banking changes the winner to two preferred slots each. These rankings depend on the addresses."))
    para(L,621,"The direct interface can supply 1,280 descriptor bits per cycle. It delegates lane selection to the testbench. The hardware front end instead accepts up to two commands per cycle, chooses free lanes and tracks completion on chip.",size=10.5)
    panel(698,"Fair comparison","The 6.19% cycle reduction above belongs to the direct interface. The primary R4 comparison pairs two executions of the same two-stream hardware, with the same bank map and command order.",78)
    end("EXPERIMENT    tests/tb_run.sv    •    tests/results.json    •    16 baseline runs")


def orders():
    start(8,"Robustness   /   Hardware dispatch","The gain depends on job order","Changing the order of independent descriptors inside each stage changes memory contention. Each row keeps the same arithmetic, input values, dependencies and outputs.",24.5)
    series=[p for p in runs["pairs"] if p["interface"]=="hw"]
    tbl=[["Order","Serial","Concurrent","Saved cycles","Time saved","Rate gain"]]
    for d in series:
        a,b=d["serial"],d["parallel"]
        tbl.append([("Original" if not d["order"] else "Order "+str(d["order"])),integer(a),integer(b),integer(a-b),f"{100*(1-b/a):.2f}%",f"{100*(a/b-1):.2f}%"])
    table(181,[89,71,91,92,86,80],tbl,22.8,(1,))
    txt(L,429,"Time saved = 1 − concurrent / serial. Rate gain = serial / concurrent − 1. Clock held fixed.",9.25,"m")
    metric(L,458,"Lowest extra-order gain","1.48%","Across orders 1 to 8")
    metric(L+177,458,"Median gain","2.70%","Across orders 1 to 8")
    metric(L+354,458,"Highest gain","3.14%","Across orders 1 to 8",155)
    head(568,"Finishing the pair sooner can delay one client")
    table(588,[179,111,113,106],[["Order 0, stream","Serial end","Concurrent end","Change"],
        ["Training","15,030","23,551","+8,521"],
        ["Inference","24,356","10,990","−13,366"]],23)
    para(L,687,"Inference waits behind training in the serial run. Once admitted alone it takes 9,326 cycles, less than the 10,990 cycles it takes with competition. These nine schedules use the same two synthetic networks. They do not predict a production latency distribution.",size=10.45)
    end("SENSITIVITY    9 hardware pairs    •    9 direct pairs    •    50 complete traces in all")


def checks():
    start(9,"Verification   /   Evidence by layer","From software to routed cells","The same input program is tested at several levels. The deepest functional check uses the final routed standard-cell netlist with synchronous RAM models and zero gate delay.",25.5)
    head(190,"How much of the execution is observable?")
    table(212,[129,153,227],[["Layer","Live runs or inputs","What the checker compares"],
        ["CPU reference","16 examples, 60 digits","Tensor arithmetic and decision labels"],
        ["Full RTL","50 complete runs","Every store, activity and final image"],
        ["Optimized logic","Both hardware schedules","Cycle count and 859 final words"],
        ["Routed dispatch","Both hardware schedules","Cycle count and 859 final words"],
        ["Extracted timing","One library corner","Delays, separately from data checks"]],24,left=(0,1,2),size=9.35,emph=(4,))
    para(L,382,"The hardware dispatcher processed 4,029 descriptors per run. Both netlist simulations reproduced the 24,356 and 23,551 cycle counts. The RTL checker sees each intermediate write. At the mapped boundary only final readback and completion time are compared.",size=10.4)
    head(453,"Failure tests that must stay visible")
    two(487,("Reset and fault accounting","Each bank map admits 464 commands. Reset cancels 48. Of 416 retired, 352 succeed and 64 carry an injected or expected error. Sixteen of those errors arrive after the write commits."),
        ("Deliberate corruption","The component suites detect 34 RTL mutations. Seven additional trace tests change a store, an address, a launch, an issue, a port, a readback or a timestamp. Each bad trace must fail."))
    para(L,614,"Checks for parity, arbitration and numerical exceptions exercise specific faults. A late write error can require software recovery. There is no transactional rollback of earlier writes.",size=10.4)
    panel(692,"What still needs verification","Execution traces cover two known networks. The design has no general proof of liveness, numerical equivalence or memory isolation for arbitrary descriptors. Timing simulation with placed SRAM remains open.",80)
    end("VERIFICATION    verification/    •    tests/test_campaign.py    •    physical/full_gate.py")


def layout():
    start(10,"Physical design   /   Academic GT2N","Where the logic was placed","The two-stream block contains 75,687 standard cells. These maps count cell origins from the final DEF in a 64 × 64 grid. Darker squares indicate more origins per bin.")
    for j,(key,label) in enumerate((("occupancy","All cells"),("registers","Sequential cells"))):
        values=maps["dispatch_"+key]
        maxn=max(map(max,values))
        x=L+267*j
        txt(x,190,label,11.7,"s")
        txt(x+242,190,"0 to "+str(maxn)+" / bin",8.6,"t",.25,"right")
        step=242/64
        for yrow,row in enumerate(reversed(values)):
            for ix,n in enumerate(row):
                if n:rect(x+step*ix,203+step*yrow,step+.1,step+.1,1-(n/maxn)**.7)
        rect(x,203,242,242,None,.05,.55)
    txt(L,462,"Separate grayscale scales. The plot excludes memory macros, power grids and package wiring.",9.3,"r",.22)
    table(488,[148,76,69,101,115],[["Top level","Cells","Pins","Wire (mm)","Die box (µm)"]]+[
        [label,integer(p["components"]),integer(p["pins"]),fmt(d["wire_um"]/1000),f'{p["width_um"]} × {p["height_um"]}']
        for k,label in (("cluster","Direct lanes"),("dispatch","Two streams")) for d in [physics[k]] for p in [d["placement"]]],24,emph=(2,))
    para(L,587,"The narrower input removes 1,120 command data bits. Scheduling adds logic and 203 sequential cells. These are separate placements with different arrival assumptions. The reduction in pin count does not establish a timing or area advantage.",size=10.35)
    panel(681,"The memory boundary changes the interpretation","The logic still includes bank selection, arbitration and parity. Four 1,024 × 33 arrays terminate at 312 pins. Their area, placement, power distribution and access paths remain outside both layouts.",90)
    end("MAPS    physical/density.json    •    physical/dispatch/routed.def.gz    •    y points up")


def timing():
    start(11,"Timing   /   One typical library","What survives a tighter clock?","The two-stream layout uses TT cells at 0.7 V and 25 °C, 40 to 150 ps input arrival and a 2.85 ns reference clock. Slack below zero indicates a failed timing check.",25.4)
    head(188,"Post-route clock sweep    /    unchanged placement and routing")
    a=read("physical/dispatch/periods.json")
    b=read("physical/dispatch/periods_5.json")
    table(210,[126,86,99,99,99],[["Cell delay test","Clock (ps)","Setup (ps)","Hold (ps)","Setup fails"]]+[
        [k,integer(v["period_ps"]),sign(v["setup_ps"]),sign(v["hold_ps"]),integer(v["setup_failures"])]
        for k,sub in (("Nominal",[a[i] for i in (0,4,5,6)]),("Early / late ±5%",b)) for v in sub],22.7,(2,6))
    para(L,414,"At nominal delay the last passing sampled clock is 2.45 ns. Applying a 5% early and late cell-delay shift moves that point to 2.55 ns. The remaining 3.273 ps hold slack is small. This sensitivity check cannot substitute for process, voltage and temperature corners.",size=10.2)
    head(489,"How the hold errors were repaired")
    two(524,("Initial extraction","At 2.85 ns, ten endpoints failed hold. Worst hold slack was −28.296 ps. The repair kept existing cells fixed and added 91 buffers before routing the modified design again."),
        ("After re-extraction","Worst hold slack improved to +8.755 ps. Setup slack changed from +406.945 to +406.812 ps. The router ended with zero supported markers. The electrical limit report was empty."))
    panel(666,"Unresolved manufacturing checks","The router skipped some LEF58 enclosure cases on V1 through V8. The 1 ns trial fails at 3,580 endpoints. There is no foundry signoff, full power grid, SRAM characterization, IR drop study or package validation. No operating frequency is guaranteed.",104)
    end("TIMING    physical/dispatch/periods*.json    •    physical/trials.json records failures")


def reproduce():
    start(12,"Reproduction   /   Audit trail","Reproduce the comparison","Start inside the extracted M12 R4 folder with Python 3.11 or newer. The default check verifies the file manifest and rebuilds the reported metrics from local evidence.")
    rect(L,180,D,119,.942)
    for i,(command,note) in enumerate((("python3 -B -S audit.py","Archived evidence only"),("python3 -B -S audit.py --rtl","Icarus, four full runs and unit tests"),("python3 -B -S audit.py --full --synth","All 50 live runs and Yosys checks"))):
        txt(L+12,205+35*i,command,9.25,"t",limit=253)
        txt(L+267,205+35*i,note,9.55,"r",limit=233)
    para(L,331,"Open Explore-M12-R4.html locally to compare schedules or inspect all digit inputs and training steps. The viewer reads embedded traces and needs no server. The physical replay has separate instructions in physical/README.md and requires the pinned external platform files.",size=10.4)
    head(403,"Design files and technical references")
    links=[
        ("R4 source and recorded results",rev,"01    X288"),
        ("R3 arithmetic core and previous review",rev.replace("m12-r4","m12-r3"),"02    X288"),
        ("GT2N research platform, pinned revision 6d28c1e","https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a","03    GEORGIA TECH"),
        ("Logic synthesis and memory transformation","https://yosyshq.readthedocs.io/projects/yosys/en/latest/","04    YOSYS"),
        ("Timing repair and buffer insertion","https://openroad.readthedocs.io/en/latest/main/src/rsz/README.html","05    OPENROAD"),
        ("Detailed routing and reference commands","https://openroad.readthedocs.io/en/latest/main/src/drt/README.html","06    OPENROAD"),
        ("Interconnect extraction and SPEF","https://openroad.readthedocs.io/en/latest/main/src/rcx/README.html","07    OPENROAD")]
    for j,(label,url,origin) in enumerate(links):
        y=439+28*j
        txt(L,y,origin,8.8,"t",.26)
        txt(L+137,y,label,10.3,"m",limit=355)
        txt(R,y,">",10,"t",align="right")
        line(L,y+8,R,y+8,.45,.6)
        c.linkURL(url,(L,H-y-7,R,H-y+14),relative=0,thickness=0)
    panel(655,"Next experiment","Substitute characterized memory macros, constrain their ports, add power delivery and repeat extraction across corners. Then test a deeper model with host transfer costs and independent request arrivals before estimating useful throughput or energy.",103)
    end("X288    M12 R4    /    Apache 2.0 for original code and RTL    •    See LICENSE and NOTICE")


for render in (opening,architecture,storage,training,inference,timelines,schedules,orders,checks,layout,timing,reproduce):
    render()
c.save()
PDF.write_bytes(pdf_buffer.getvalue())
