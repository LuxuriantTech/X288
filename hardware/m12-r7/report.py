"""Build the monochrome M12 R7 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R7-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R7 A full Transformer block on 256 simulated cores")
c.setSubject("A cycle-by-cycle study of data movement, computation and numerical fidelity")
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
    txt(R, 37, "M12   /   R7       01 JAN 2027", 8, "t", 0.15, "right")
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


frames = read("block/results.json")["frames"]
pairs = read("block/pairs.json")["tests"]
quality = read("quality/results.json")
from model import block as ref


def bars(y, items, ceiling, unit=""):
    for i, (name, value, label) in enumerate(items):
        yy = y + i * 27
        txt(L, yy+11, name, 9.5, "m", limit=132)
        rect(L+138, yy+1, 268, 12, .94)
        rect(L+138, yy+1, 268*value/ceiling, 12, .08 if i==len(items)-1 else .43)
        txt(R, yy+11, str(label)+unit, 9.45, "t", .06, "right", 96)


def cover():
    start(1,"Hardware research   /   Design review","A Transformer block on 256 cores",
          "A cycle-by-cycle test of a causal decoder. We changed how weights arrive and when computation starts, then checked every stage against an integer reference.",25)
    rect(L,185,D,193,.08)
    txt(L+21,213,"X288   /   M12 R7       •       FORWARD PASS",9.6,"t",1)
    txt(L+21,283,"2,835",52,"b",1)
    line(L+181,267,L+245,267,1.8,1)
    for dy in (-6,6):
        line(L+245,267,L+236,267+dy,1.8,1)
    txt(L+268,283,"1,161",52,"b",1)
    txt(L+23,310,"Serial, eight-bit weights",11,"m",1)
    txt(L+270,310,"Striped, four-bit weights",11,"m",1)
    txt(L+23,352,"CLOCKS FROM FIRST INPUT TO LAST OUTPUT    /    SAME VALUES",9.7,"t",1)
    metric(L,405,"Input traffic","−48.48%","8,448 to 4,352 bytes")
    metric(L+177,405,"Block latency","−59.05%","Cycles at fixed port width")
    metric(L+354,405,"Stage checks","94,208","23 frames, 14 tensors each")
    head(518,"What changed")
    para(L,552,"The first result comes sooner because the block starts before all weights arrive. The last projection consumes columns in pairs, so it can also start before its full matrix is present. With eight-bit weights throughout, scheduling alone cuts the count to 2,185 cycles.")
    para(L,627,"A second independent input reuses the weights already in the block. The two outputs require 1,883 cycles together, compared with 2,322 cycles for two separate optimized runs.")
    panel(693,"Scope of evidence","These are RTL simulation clocks for a small, untrained block. There is no physical clock rate, fabricated X288, energy measurement, full language model or comparison with an NVIDIA system.",76)
    end("Digital design review    /    January 2027    /    Apache-2.0")


def architecture():
    start(2,"Architecture   /   Integration","How the block moves data",
          "A single 32-bit stream feeds local storage. The controller schedules projections on the same core array, with separate RTL logic for normalization, masking and residuals.")
    block(L,190,135,51,"32-bit input","Ready / valid")
    block(L+170,190,169,51,"Frame receiver","One elastic word",True)
    block(L+374,190,135,51,"Activation banks","A + optional B")
    arrow(L+135,216,L+170,216)
    arrow(L+339,216,L+374,216)
    block(L,289,135,54,"Weight store","8,192 signed bytes")
    block(L+170,289,169,54,"Stage controller","Gather and issue",True)
    block(L+374,289,135,54,"Tensor registers","Intermediate results")
    line(L+205,241,L+205,260)
    line(L+205,260,L+67,260)
    arrow(L+67,260,L+67,289)
    arrow(L+254,241,L+254,289)
    line(L+441,241,L+441,260)
    line(L+441,260,L+305,260)
    arrow(L+305,260,L+305,289)
    arrow(L+135,316,L+170,316)
    arrow(L+374,316,L+339,316)
    arrow(L+254,343,L+254,394)
    rect(L,394,339,185,.97,.05,.8)
    txt(L+169,415,"32 islands × 8 mixed cores",11.4,"b",.02,"mid")
    for t in range(8):
        for h in range(4):
            for j in range(8):
                rect(L+16+h*79+8.9*j,428+t*15,7,10,.12 if h%2==0 else .44)
    txt(L+169,565,"8 tokens × 4 heads × 8 lanes",9.2,"t",.09,"mid")
    line(L+339,430,L+370,430)
    line(L+370,430,L+370,363)
    line(L+370,363,L+406,363)
    arrow(L+406,363,L+406,343)
    block(L+387,393,122,55,"Side operations","RMS, softmax, add")
    arrow(L+427,393,L+427,343)
    arrow(L+462,343,L+462,393)
    block(L+387,524,122,55,"32-bit output","64 words per input",True)
    line(L+493,343,L+520,343)
    line(L+520,343,L+520,551)
    arrow(L+520,551,L+509,551)
    head(620,"Where the simulation is idealized")
    para(L,654,"Two 4,096-bit operand registers supply the 256 lanes at each issue. Behavioral storage allows many simultaneous reads. The arrows describe functional transfers. Physical fan-out, wire delays, SRAM port conflicts and the cost of the nonlinear units remain open.")
    panel(710,"Reading guide","Pages 3 to 5 cover mapping and arithmetic. Pages 6 to 9 isolate data movement. Pages 10 to 14 cover verification, numerical error, physical constraints and reproduction.",61)
    end("Figure 1    /    Block-level paths    /    Also available as architecture.svg")


def mapping():
    start(3,"Compute   /   Mapping","What each core computes",
          "Every issued DOT2 beat reaches all 256 cores. Each core multiplies two signed byte pairs and adds the products to a 32-bit accumulator. The same lanes serve nine reductions.")
    counts=[("Query, key, value",3,16),("Query × key",1,4),("Probability × value",1,4),
            ("Output projection",1,16),("Hidden projection",2,16),("Down projection",1,32)]
    table(190,[156,77,91,88,97],[("Reduction","Vectors","Pairs / vector","DOT2","Products")]+
          [(name,n,k,f"{n*k*256:,}",f"{n*k*512:,}") for name,n,k in counts]+
          [("One block",9,"136 total","34,816","69,632")],h=25,emph=(7,))
    head(426,"One lane has two interpretations")
    para(L,459,"For a flat lane index i, the token is floor(i / 32), the head is floor(i / 8) modulo 4 and the channel is i modulo 32. In the score phase, i modulo 8 selects a source token. In the context phase it selects a channel within the head.")
    rect(L,523,D,59,.94)
    txt(L+13,544,"EXAMPLE   /   LANE 117   /   ZERO-BASED",8.6,"t")
    txt(L+13,567,"Token 3     •     Head 2     •     Source 5 in scores     •     Channel 21 in context",10.8,"m",limit=D-26)
    two(618,("Array cadence","One zero LOAD precedes each reduction. Reusing an accumulator spaces DOT2 accepts by four clocks. The controller holds operands stable until acceptance."),
        ("Utilization","All lanes issue together on 136 clocks out of 1,161. This is 11.71% of elapsed clocks. The remaining time includes transfer, dependencies, side operations and readback."))
    panel(716,"Compute boundary","The R5 cores retain their mixed arithmetic. This block uses signed DOT2 and LOAD on context zero. It does not exercise the BF16 path.",64)
    end("Evidence    /    array/m12_array.sv    +    block/tb.sv    +    block/results.json")


def math_path():
    start(4,"Numerics   /   Contract","One complete forward pass",
          "The input has eight embedded tokens with 32 channels each. Both residual paths use the same scale. The table gives the integer operations in execution order.")
    data=[("Stage","Shape","Operation before storage"),
          ("First RMSNorm","8 × 32","Normalize each row of X"),
          ("Q, K, V","3 × 8 × 32","Apply three 32 × 32 matrices and divide by 16"),
          ("Scores","8 × 4 × 8","Dot each query and key, then divide by 181"),
          ("Probability","8 × 4 × 8","Mask future keys, normalize visible mass to 127"),
          ("Context","8 × 32","Multiply probabilities by values and divide by 127"),
          ("Projection","8 × 32","Apply the output matrix and divide by 32"),
          ("First residual","8 × 32","Add the original X"),
          ("Second RMSNorm","8 × 32","Normalize the first residual"),
          ("Hidden","8 × 64","Apply two groups of 32 outputs and divide by 16"),
          ("ReLU","8 × 64","Replace every negative value with zero"),
          ("Down","8 × 32","Apply the 32 × 64 matrix and divide by 32"),
          ("Final residual","8 × 32","Add the first residual to the down projection")]
    table(181,[116,83,310],data,h=23,left=(0,1,2),size=9.35,emph=(7,12))
    head(518,"Scaling and rounding")
    para(L,551,"The input and weights use units of 1/16. RMSNorm produces 1/32 units with unit gain and epsilon 1/256 in real coordinates. For integer row a, each normalized element is 32 × a[i] divided by the square root of (1 + sum of squares / 32).")
    para(L,616,"Divide a query–key sum by 181, the nearest integer to 64 × √8, to express scores in sixteenths. Scores retain 16 bits. Signed byte stages round ties away from zero and clip to [−127, 127]. The context denominator remains 127 after probability rounding.")
    panel(700,"Scope of the block","Inputs and coefficients are generated deterministically. There are no learned gains, biases, positional operations, vocabulary head, tokenizer, optimizer or backward pass.",66)
    end("Numerical contract    /    model/block.py    +    block/exp.svh")


def attention():
    start(5,"Attention   /   Causality","Which tokens can influence a query?",
          "For each query, the maximum and denominator use only visible keys. The array still evaluates the full score matrix. Masked scores contribute zero probability.")
    a=ref.forward(ref.inputs(288))["prob"]
    txt(L,197,"HEAD 1    /    SEED 288    /    INTEGER MASS OUT OF 127",9.1,"t")
    x=L+37
    for j in range(8):
        txt(x+48*j+23,231,"K"+str(j+1),9,"m",.13,"mid")
    txt(R-22,231,"Sum",9.2,"s",.1,"mid")
    for t in range(8):
        y=241+t*37
        txt(L+9,y+22,"Q"+str(t+1),9,"m")
        row=a[t*32:t*32+8]
        for j,k in enumerate(row):
            g=.965-.89*k/127 if j<=t else 1
            rect(x+48*j,y,46,35,g,.84,.35)
            txt(x+48*j+23,y+22,k if j<=t else "·",10.2,"t",
                (.12 if g>.48 else 1) if j<=t else .5,"mid")
        txt(R-22,y+22,sum(row),9.9,"t",.05,"mid")
    para(L,564,"Each dot marks a masked future position. Rounding can move the total above or below 127. The explorer shows the four heads for each of the three RTL input seeds.",size=10.4)
    head(624,"A lookup table replaces the exponential")
    para(L,656,"The table stores the rounded value of 32,767 × exp(−i / 16) for score distances from 0 to 192. Larger distances map to zero. A test rebuilds these entries with 70-digit decimal precision. A visible maximum always contributes a nonzero term.")
    panel(714,"Why the sum varies","Two tied visible keys each receive 64, for a total of 128. Six tied keys each receive 21, for a total of 126. Page 11 quantifies this effect over 1,024 rows.",64)
    end("Figure 2    /    Query rows and key columns use one-based labels")


def transfer():
    start(6,"Data movement   /   Receiver","Fewer transactions per input",
          "A conventional addressed write and a streaming load provide different services. We measured both at a 32-bit data width before measuring the complete R7 block.")
    table(188,[163,82,82,90,92],[("Transport only","Bytes","Words","R6 clocks","R7 clocks"),
        ("Eight-bit weights","8,448","2,112","10,560","2,113"),
        ("Four-bit weights","4,352","1,088","5,440","1,089")],h=29,emph=(2,))
    two(312,("R6 addressed interface","One island with eight cores and functional IHP SRAM models accepts an addressed command and returns a response. Each write takes five clocks. Separate readback verifies storage."),
        ("R7 sequential receiver","One slot buffers the next word. On a ready sink, it commits a write and accepts the next input on the same edge. An internal counter supplies sequential addresses."))
    head(435,"Write and refill on the same clock")
    for k in range(6):
        xx=L+114+66*k
        txt(xx+31,479,str(k+1),9.2,"t",.1,"mid")
        for j in range(2):
            present=(k-j>=0 and k-j<5)
            rect(xx,490+32*j,62,28,(.13 if j==1 else .9) if present else 1,.68,.45)
            txt(xx+31,508+32*j,"W"+str(k-j) if present else "·",9.4,"t",1 if present and j==1 else .1,"mid")
    for j,name in enumerate(("Source accepted","Sink committed")):
        txt(L,508+32*j,name,10,"m")
    para(L,580,"In a five-word example the first clock fills the slot and the sixth drains it. Early or missing end markers raise a sticky fault. Tests also cover reset during a held write, source bubbles and a blocked final commit.")
    panel(672,"What the numbers compare","The R6 endpoint supports routing and individual acknowledgments. The R7 receiver writes to one ready sink. The table excludes verification reads, compute and physical memory latency. The R7 block has a separate baseline on page 7.",91)
    end("Receiver experiments    /    transfer/audit.py    +    transfer/results.json")


def timing():
    start(7,"Latency   /   Controlled comparison","Separating the three changes",
          "Every row uses the same block, same operands and same 32-bit interface. For each seed all six schedules produce identical intermediate tensors and output bytes.")
    labels=["Serial 8","Overlap 8","Striped 8","Serial 4","Overlap 4","Striped 4"]
    bars(190,[(labels[i],f["counters"]["cycles"],f'{f["counters"]["cycles"]:,}') for i,f in enumerate(frames[:6])],2835," cycles")
    head(388,"One path from the baseline to the shortest run")
    table(415,[191,89,112,117],[("Change","Cycles","Clocks saved","Cumulative"),
         ("Serial, eight bits","2,835","0","0.00%"),
         ("Pack signed weights","1,811","1,024","36.12%"),
         ("Overlap eligible phases","1,289","522","54.53%"),
         ("Stream W2 in pairs","1,161","128","59.05%")],h=25,emph=(4,))
    para(L,572,"At fixed eight-bit width, changing the schedule alone saves 650 clocks, or 22.93%. With compact weights, it saves the same 650 clocks against the shorter baseline, or 35.89%. Packing preserves every coefficient in this experiment.")
    para(L,643,"The counter starts on the first input transfer and includes the last of 64 output words. Reset and host packing are outside this interval. All three original fixtures produce the same timing because the schedule is data-independent.")
    panel(710,"Important comparison","The 2.44× cycle ratio compares two R7 schedules. There is no matching complete R6 block measurement and no clock-frequency or tokens-per-second conversion.",61)
    end("Single-context experiment    /    block/results.json    +    X288-M12-R7-cycles.csv")


def stripes():
    start(8,"Scheduling   /   Commit thresholds","The last matrix arrives in stripes",
          "The down projection maps 64 hidden channels to 32 outputs. A single DOT2 step needs just two columns across the 32 output rows. The stream places those values together.")
    txt(L,196,"A    /    OUTPUT ROW ORDER",9,"t")
    txt(L+267,196,"B    /    ORDER OF CONSUMPTION",9,"t")
    for j in range(2):
        x=L+267*j
        for row in range(8):
            for col in range(8):
                idx=(8*row+col if not j else 8*col+row)
                rect(x+col*30,213+row*16,28,14,.12 if idx<8 else .93,.7,.35)
        txt(x,365,["The next row needs a long stride.","The next row follows immediately."][j],9.6,"m")
    para(L,397,"The enlarged sample shows eight output rows and eight pairs of columns. Black cells mark the first eight pairs in memory. In the actual matrix each stripe has 64 bytes after expansion. A four-bit stripe arrives in eight 32-bit words.")
    head(473,"When execution can begin")
    table(498,[174,114,106,115],[("Stage","Expanded bytes","4-bit words","8-bit words"),
        ("First RMSNorm","256","64","64"),
        ("Query projection","1,280","192","320"),
        ("Value and attention","3,328","448","832"),
        ("End of hidden weights","6,400","832","1,600"),
        ("First W2 pair","6,464","840","1,616"),
        ("Last W2 pair","8,448","1,088","2,112")],h=23,emph=(5,))
    panel(693,"Only committed words count","W2 pair j can issue after 6,400 + 64 × (j + 1) expanded bytes have committed and the previous phase has finished. The array still observes its four-clock dependency between issues.",76)
    end("Figure 3    /    Matrix order and cumulative load thresholds    /    block/m12_block.sv")


def reuse():
    start(9,"Memory reuse   /   Independent contexts","Two inputs, one set of weights",
          "A second 256-byte activation bank can fill while the first result drains. The two independent contexts share weights and never share attention state. Computation stays serial.")
    metric(L,188,"Input words","2,176 → 1,152","47.06% less input traffic")
    metric(L+177,188,"Clocks saved","439","18.91% fewer cycles")
    metric(L+354,188,"Weights","One load","Two distinct input arrays")
    head(293,"An uninterrupted pair")
    for k,(time,caption) in enumerate([
        ("1,089","The last weight commits. The staging bank can receive input B."),
        ("1,154","The final word of B commits. All 256 bytes are ready."),
        ("1,161","The downstream consumer accepts the last output word of A."),
        ("1,162","The first normalization phase of B begins."),
        ("1,883","The final word of B leaves the block.")]):
        yy=328+25*k
        txt(L+51,yy,time,10,"t",.05,"right")
        if k<4: line(L+67,yy-3,L+67,yy+22,.7,.27)
        rect(L+64,yy-6,6,6,.1)
        txt(L+82,yy,caption,10,"r",limit=D-82)
    table(466,[169,87,86,79,88],[("Test","In words","Out words","End A","End B"),
        ("Two cold runs","2,176","128","1,161","2,322"),
        ("Shared, ready","1,152","128","1,161","1,883"),
        ("Delayed input B","1,152","128","1,161","2,038"),
        ("Output stalls","1,152","128","1,193","1,947")],h=24,emph=(2,))
    para(L,616,"A uses seed 288. B replaces only the input tensor with seed 1207. The two outputs differ from one another and match both cold runs byte for byte. The late case delays B until 1,250 cycles have elapsed. The stalled consumer holds two of every six clocks.")
    panel(698,"Result validity","With a malformed second frame, seven output words had already transferred. Treat the pair as provisional until done. Discard both results on fault and apply reset before reuse.",70)
    end("Two-context experiment    /    block/pair_tb.sv    +    block/pairs.json")


def validation():
    start(10,"Verification   /   RTL","A check at every stage",
          "The simulator receives input words and control signals. A separate integer reference reconstructs expected tensors. The bench never supplies an intermediate answer to the block.")
    table(184,[190,62,257],[("Test family","Frames","What it checks"),
          ("Three seeds × six schedules",18,"Full equivalence across packing and timing"),
          ("Paced eight-bit input",1,"One offered word every five clocks"),
          ("Stalled compact input",1,"Source bubbles and held output"),
          ("Changed suffix",1,"Future tokens cannot alter earlier outputs"),
          ("Extreme coefficients",1,"Signed fields, clipping and saturation"),
          ("All zero",1,"RMS denominator and tied scores")],h=25,left=(0,2),size=9.4)
    head(397,"What the checks cover")
    para(L,430,"Each of the 23 frames exposes 4,096 values in 14 tensors. The checker compares all 94,208 values, then the 5,888 bytes sent over the output port. It also checks each committed address, word, phase duration, vector count and accepted core mask.")
    para(L,506,"Tests deliberately corrupt a score, probability, context, residual output, output word, counter or phase duration. Each of the seven changes must fail verification. A separate array bench injects two parity errors, tests cancellation and exercises blocked replies.")
    two(598,("Paced source","At one input word every five clocks, the R7 serial eight-bit path takes 11,279 cycles. This synthetic control isolates input pacing."),
        ("Interrupted stream","Compact striped mode takes 1,384 cycles with bubbles and 42 stalled output clocks. The result remains byte-identical to the clean run."))
    panel(704,"Independent replays","Windows with Icarus Verilog 13 and Linux with Icarus Verilog 12 agreed on the 23 frames and seven reuse tests. The release includes compact digests and counters. Live replay rebuilds the traces.",70)
    end("Execution checks    /    block/audit.py --full    +    block/reuse.py --rtl")


def fidelity():
    start(11,"Verification   /   Numerical fidelity","How much precision is lost?",
          "A separate binary64 implementation uses the same inputs and weights. It computes the block with floating-point normalization, scaled dot products and a causal softmax.")
    y=quality["stages"]["y"]
    metric(L,187,"Mean cosine",f'{y["cosine_mean"]:.6f}',"Output across 32 seeds")
    metric(L+177,187,"Mean absolute error",f'{y["mae_mean"]:.6f}',"Real output units")
    metric(L+354,187,"Worst error",f'{y["max_abs"]:.6f}',"Single element, seed 9")
    data=[("Stage","Mean MAE","Peak error","Mean cosine")]
    for name,key in [("First RMSNorm","n1"),("Raw scores","scores"),("Visible probabilities",None),
                    ("Context","ctx"),("First residual","r1"),("Second RMSNorm","n2"),("ReLU","act"),
                    ("Down projection","down"),("Final residual","y")]:
        d=quality["stages"][key] if key else quality["attention"]["visible_only"]
        data.append((name,*[f'{d[k]:.6f}' for k in ("mae_mean","max_abs","cosine_mean")]))
    table(284,[168,112,112,117],data,h=22.5,emph=(9,))
    head(551,"Rounding and masking")
    para(L,582,"All 3,584 masked entries were zero. Of 1,024 attention rows, 708 summed exactly to 127. The range was 125 to 129. Each reference also passed 224 prefix-change tests. Seed 18 had the largest output mean absolute error, 0.030369.")
    para(L,653,"The analysis uses seeds 288, 1207, 4711 and 1 through 29. Each seed changes both the inputs and weights. Only the first three are the main RTL fixtures.",size=10.4)
    panel(711,"What this tells us","Cosine similarity describes the direction of a small untrained tensor. It cannot establish language quality, retrieval accuracy, long-context stability or training convergence.",62)
    end("Software-only precision study    /    quality/audit.py    +    quality/results.json")


def limits():
    start(12,"Design review   /   Physical constraints","The next bottleneck is local storage",
          "Shorter external transfers expose a demanding internal read pattern. A physical implementation must deliver operands to the core array without assuming unlimited register ports.")
    metric(L,185,"Per DOT2 beat","1,024 B","Two pairs for each of 256 lanes")
    metric(L+177,185,"Per block","136 KiB","Logical operand deliveries")
    metric(L+354,185,"External input","4.25 KiB","Compact cold request")
    head(293,"How much data could be shared?")
    table(319,[178,93,123,115],[("Reduction family","Beats","Distinct B / beat","Total bytes"),
          ("Q, K, V, O, two hidden",96,80,"7,680"),
          ("Query × key",4,128,"512"),
          ("Probability × value",4,128,"512"),
          ("Down",32,80,"2,560"),
          ("Total",136,"Variable","11,264")],h=24,emph=(5,))
    para(L,498,"For a linear projection, a beat needs two bytes from each of eight tokens and two weights for each of 32 output channels. These 80 distinct bytes fan out to 1,024 operand bytes. Attention uses two sets of 64 bytes. This count assumes perfect sharing within each beat.")
    para(L,576,"The 11 KiB total counts source addresses once per beat. It excludes intermediate writes, nonlinear reads, parity, padding and interconnect overhead. Both layouts reproduce all nine reductions on the three seeds.")
    head(658,"What a banked read model shows")
    para(L,690,"With 32 independent 16-bit banks per operand, linear placement takes 2,592 read rounds. Using (row + pair) modulo 32 takes 136. Both assume free broadcast and a transposed value matrix. These are isolated read rounds. They exclude writes, routing and timing.")
    end("Derived operand demand    /    block/banks.py    /    Separate from RTL timing")


def replay():
    start(13,"Reproduction   /   Procedures","How to reproduce the experiment",
          "Extract the standalone archive or enter hardware/m12-r7 in the tagged repository. Use Python 3.11 or newer. Offline checks use only the standard library.")
    for j,(label,cmd,info) in enumerate([
        ("01   Check the archive","python -B -S audit.py","Verify file hashes, fixtures, arithmetic, precision metrics, cycle predictions, stage digests and generated exports. This mode does not start a simulator."),
        ("02   Run the continuous integration subset","python -B -S audit.py --rtl","Install Icarus Verilog with iverilog and vvp on PATH. Replay the array and receiver tests, seven selected frames and all seven reuse tests."),
        ("03   Run all hardware cases","python -B -S audit.py --full","Repeat all 23 single frames, including the three input seeds and six schedules, plus the same array, receiver and paired checks. Temporary traces are verified before removal."),
        ("04   Inspect the results","Explore-M12-R7.html","Open this file offline. Switch seed, attention head, output token and schedule. The cycle CSV includes all 30 block bench cases. Faulted output is provisional.")]):
        y=193+j*127
        txt(L,y,label,12.4,"s")
        rect(L,y+13,D,31,.928)
        txt(L+12,y+33,cmd,10.5,"t")
        para(L,y+65,info,size=10,lead=14.1,limit=y+100)
    panel(699,"Rebuilding the report","Use ReportLab 4.4.10 and the included IBM Plex fonts with python -B report.py. For source changes use a separate working copy. A changed artifact invalidates the recorded file inventory.",70)
    end("Reproduction    /    README.md    +    audit.py    +    SHA256SUMS")


def evidence():
    start(14,"Evidence   /   Distribution","Reading the release",
          "The tag m12-r7 identifies a hardware research prerelease. It preserves the earlier hardware studies and the separate software release series.")
    head(201,"Find the evidence behind each statement")
    table(229,[188,321],[("Artifact","Contents"),
        ("model / block.py","Executable integer definition of all 14 stages"),
        ("array / m12_array.sv","Generated hierarchy of 256 R5 cores"),
        ("transfer / results.json","Two input widths and frame-level stress tests"),
        ("block / results.json","Source hashes, timing and layer checksums"),
        ("block / pairs.json","Independent contexts, malformed input and recovery"),
        ("quality / results.json","Floating-point comparison over 32 seeds")],h=23,left=(0,1))
    head(427,"Sources and prior work")
    base="https://github.com/LuxuriantTech/X288"
    for j,(name,desc,url) in enumerate([
        ("R7 release","Report, explorer, archive, cycle table and integrity checks",base+"/releases/tag/m12-r7"),
        ("R7 design","Source, test benches and instructions for local reproduction",base+"/tree/m12-r7/hardware/m12-r7"),
        ("R7 execution","Controller, array interface and the two frame benches",base+"/tree/m12-r7/hardware/m12-r7/block"),
        ("R6 baseline","Earlier addressed transport and separate host GPU experiments",base+"/tree/c5e601a96ecdf1035fc08829ff3d460bf6c01432/hardware/m12-r6"),
        ("R5 source","Earlier core, mixed arithmetic and local memory",base+"/tree/c14481c5f31ceb00f72b48eec311e468950a755f/hardware/m12-r5"),
        ("IHP Open PDK","SG13G2 memory models in the receiver comparison","https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26"),
        ("Icarus Verilog","Event-driven simulation and SystemVerilog compiler","https://github.com/steveicarus/iverilog"),
        ("Yosys","Structural checks for the core array","https://github.com/YosysHQ/yosys")]):
        y=458+25*j
        txt(L,y,name,9.6,"s",limit=116)
        line(L,y+2,L+fm.stringWidth(name,"s",9.6),y+2,.45)
        txt(L+123,y,desc,9.55,"r",limit=D-123)
        c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
    panel(682,"Distribution and limitations","Original X288 code and RTL use Apache-2.0. NOTICE covers the IHP models and IBM Plex fonts. This review supplies no foundry sign-off, manufacturing files for an integrated chip, HBM validation or MLPerf submission.",83)
    end("X288   /   M12 R7    /    Hardware research prerelease    /    LuxuriantTech")


if __name__ == "__main__":
    for render in (cover,architecture,mapping,math_path,attention,transfer,timing,stripes,reuse,
                   validation,fidelity,limits,replay,evidence):
        render()
    c.save()
    PDF.write_bytes(pdf_buffer.getvalue())
