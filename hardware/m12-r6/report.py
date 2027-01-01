"""Build the monochrome M12 R6 design review with ReportLab 4.4.10."""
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
PDF = ROOT / "X288-M12-R6-EN.pdf"
pdf_buffer=BytesIO()
c = canvas.Canvas(pdf_buffer, pagesize=A4, invariant=1, pageCompression=1)
c.setTitle("X288  /  M12 R6 Scaling to 256 simulated cores")
c.setSubject("RTL fabric, projected memory traffic and Google Colab measurements")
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
    txt(R, 37, "M12   /   R6       01 JAN 2027", 8, "t", 0.15, "right")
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

sim = read("sim/results.json")
host = read("host.json")
rtl = read("rtl/results.json")["cases"]
train = read("training/results.json")["runs"]
models = sorted((read(p) for p in (ROOT/"inference").glob("qwen3-*.json")), key=lambda m: m["parameters"])
sizes = [m["model"].split("-")[-1] for m in models]
device = "A100" if "A100" in host["hardware"] else "G4"
largest = sizes[-1]


def bars(y, items, ceiling, unit, width=283):
    for i, (name, value, label) in enumerate(items):
        yy = y + i * 27
        txt(L, yy+11, name, 9.4, "m", limit=132)
        x = L+139
        rect(x, yy, width, 14, .93)
        rect(x, yy, max(.6, width*value/ceiling), 14, .14 if i%2==0 else .44)
        txt(R, yy+11, label+unit, 9.1, "t", align="right", limit=D-144-width)


def cover():
    start(1, "Design review", "X288 M12 R6", "How far can a banked, eight-core design scale? We tested a 32-island fabric and measured the cost of moving operands through its host interface.", 35)
    metric(L,185,"RTL simulation","256 cores","32 islands active in one design")
    metric(L+176,185,"Two-tile RTL test","−37.88%","Fewer cycles with a shared input")
    metric(L+352,185,"Colab  /  "+device,"Qwen3 "+largest,"Largest BF16 checkpoint tested")
    head(290,"Sharing one input removed 448 writes")
    para(L,325,"Eight output rows use the same input vector. Sending that vector once instead of eight times cut the cycle count from 5,914 to 3,674 in a two-tile RTL test. All partial sums agreed. This change uses the existing instruction format and needs no additional SRAM.",limit=387)
    bars(399,[("Private input",5914,"5,914"),("Shared input",3674,"3,674")],5914," cycles",268)
    txt(L,468,"One eight-core island, unit lane pitch, low-bit bank selection. Includes host writes and readback.",9.1,"m")
    head(507,"How to read the evidence")
    table(531,[109,262,138],[
        ("Pages","Question","Evidence"),
        ("02 to 04","Do the 32 islands communicate correctly?","Verilog simulation"),
        ("05 to 06","Where does bank contention limit scaling?","CUDA model"),
        ("07 to 08","Which optimization survives host traffic?","Matched RTL tiles"),
        ("09 to 11","Which models fit and how do they behave?","PyTorch on "+device),
        ("12 to 14","What is missing and how can I verify this?","Limits and replay")],h=22.8,left=(0,1,2))
    panel(699,"Scope of the results","The 256 cores are simulated. The neural networks ran directly on a single NVIDIA GPU. The project has no fabricated X288, measured chip power, full transformer mapping or commercial performance ranking.",76)
    end("DESIGN REVIEW    /    M12-R6    /    Hardware research prerelease")


def design():
    start(2,"Architecture","From one island to thirty-two","R6 leaves each R5 compute island intact. A new host interface selects one or more islands with a 32-bit mask. An island owns its data and executes its own commands.")
    block(L,188,135,49,"Host request","One outstanding")
    arrow(L+135,212,L+166,212)
    block(L+166,188,343,49,"Command distribution","Mask, operation, address and payload",True)
    arrow(L+337,237,L+337,275)
    rect(L+166,275,343,272,1,.1,.9)
    txt(L+337,295,"ISLAND   i     /     0 TO 31",8.6,"t",align="mid")
    block(L+177,307,321,37,"Two-stream dispatcher","32 independent contexts")
    arrow(L+337,344,L+337,364)
    for i in range(8):
        x=L+177+40.5*i
        rect(x,364,37,29,.92,.35)
        txt(x+18.5,382,"C"+str(i),9.2,"s",align="mid")
    txt(L+337,411,"BF16 with FP32 accumulation   /   signed INT8 pairs",9,"m",align="mid")
    arrow(L+337,418,L+337,437)
    block(L+177,437,321,34,"Eight bank arbiters","One transfer per bank per cycle")
    for x,title,sub in [(L+177,"Data SRAM","8 × 512 × 32 bits"),(L+342,"Parity SRAM","8 × 512 × 8 bits")]:
        arrow(x+78,471,x+78,491)
        block(x,491,156,40,title,sub)
    block(L,275,135,50,"Response register","Hold until ready")
    arrow(L+67,275,L+67,237)
    block(L,421,135,62,"Return path","Read or reduce")
    arrow(L+166,452,L+135,452)
    arrow(L+67,421,L+67,325)
    txt(L,511,"32-bit sums wrap.",9.2,"m")
    txt(L,527,"Parity guards each nibble.",9.2,"m")
    head(582,"Capacity is local to each island")
    table(607,[149,104,121,135],[("System","Contexts","Data SRAM","Parity SRAM"),
        ("One island","32","16 KiB","4 KiB"),("32 islands","1,024","512 KiB","128 KiB")],emph=(2,))
    para(L,710,"The 512 KiB total is split into 32 address spaces. The host can copy a word between islands or broadcast a write. No cache coherence, global load instruction or external memory controller is assumed.",limit=766)
    end("DESIGN    /    rtl/m12_fabric.v    /    rtl/r5/memory/m12_sram.v")


def contract():
    start(3,"Interface","Ordering across independent islands","A request transfers when valid and ready are high on a clock edge. A reply stays stable under backpressure. A second request waits until the previous reply has been consumed.")
    head(194,"A command can target many islands")
    table(220,[51,91,367],[
        ("Code","Operation","Effect"),
        ("0","WRITE","Store a 32-bit word at the same local address in each target."),
        ("1","READ","Return one word. The mask must name a single island."),
        ("2","COPY","Read the source, then store the word in every destination."),
        ("3","SUM","Reduce the selected words by addition modulo 2³²."),
        ("4, 5","PUSH 0, 1","Admit one descriptor per target to the indicated stream."),
        ("6","FENCE","Wait for completion and report the fault bitmap."),
        ("7","Reserved","Reject the request before it reaches any island.")],h=24.7,left=(0,1,2))
    head(455,"What the 80-bit descriptor carries")
    x=L
    for label,bits,width in [("Flags",8,58),("B step",8,55),("A step",8,55),("Terms",8,54),("Gate",12,72),("Dest.",12,71),("B",12,72),("A",12,72)]:
        rect(x,482,width,40,.94,.18)
        txt(x+width/2,498,label,9,"s",align="mid")
        txt(x+width/2,513,f"{bits} bits",8,"t",align="mid")
        x+=width
    txt(L,539,"Bit 79",8.6,"t")
    txt(R,539,"Bit 0",8.6,"t",align="right")
    two(576,("Admission and completion","An admitted descriptor may still be executing. Fence the affected islands before consuming a dependent result. Each target acknowledges only once, even if its neighbors stall."),
        ("Errors and reset","A failed source read suppresses a copy. Reset flushes outstanding work and clears error status. Writes already committed to SRAM persist. A partial multicast has no rollback."))
    panel(690,"A host bottleneck remains","A 32-bit write can broadcast a shared value cheaply. Distinct weights still require separate transfers. The central return path and the unpipelined reduction tree have no physical timing guarantee.",80)
    end("INTERFACE    /    rtl/README.md    /    Transaction contract and descriptor map")


def fabric():
    start(4,"Functional test","How many cores issue at once?","The largest Icarus run instantiates 32 complete islands. Every core executes both arithmetic modes. The testbench observes accepted arithmetic operations separately from occupied contexts.")
    head(190,"The same directed work per island")
    rows=[("Cores","DOT2 issues","BF16 issues","Peak issues / cycle","Test cycles")]
    for item in rtl.values():
        u=item["counters"]
        rows.append(tuple(f"{u[k]:,}" for k in ("cores","dot2","bf16","peak_mac","cycles")))
    table(216,[73,103,103,132,98],rows,h=24,emph=(4,))
    para(L,366,"At peak, all 256 cores had work outstanding. The largest number accepting arithmetic operations on one edge was 64. Signed byte pairs and BF16 operations issued together on 19 cycles of the 154-cycle command window.",limit=423)
    head(449,"Two different ways to count work")
    bars(480,[("Peak occupied cores",256,"256"),("Peak issues per cycle",64,"64")],256,"")
    para(L,558,"The command window stays at 154 cycles as the test replicates an independent program on each island. The whole test grows because it also initializes, checks and deliberately interrupts transactions. Comparing those totals would conflate verification work with throughput.",limit=626)
    two(666,("Numerical checks","The largest run reads 512 output words and eight reduced sums. It exercises 2,048 DOT2 and 1,024 BF16 issues, with no numerical mismatch."),
        ("Fault checks","The same run includes five expected fault replies, three resets and a partially admitted multicast. Four intentionally broken versions exercise the testbench itself."))
    end("RTL    /    rtl/tb.sv    /    rtl/results.json    /    Icarus Verilog 13.0")


def simulation():
    start(5,"Simulation protocol","What a CUDA block models","One block represents one eight-core island for a complete projection. Its eight threads issue memory requests and also arbitrate the eight simulated banks. The CUDA clock and model clock are separate.")
    block(L,190,150,51,"Synthetic operands","Signed bytes or BF16")
    arrow(L+150,216,L+176,216)
    block(L+176,190,155,51,"Stage a tile","Outside model time")
    arrow(L+331,216,L+357,216)
    block(L+357,190,152,51,"Local storage","4,096 words per island",True)
    arrow(L+433,241,L+433,269)
    block(L+357,269,152,54,"Read A, then B","32 terms per lane")
    arrow(L+357,296,L+331,296)
    block(L+176,269,155,54,"Compute and store","D seeds the next tile")
    arrow(L+176,296,L+150,296)
    block(L,269,150,54,"Check every row","CPU scalar reference")
    head(367,"Three projections at six scales and three layouts")
    table(392,[106,86,88,102,127],[
        ("Arithmetic","Inputs","Outputs","Tiles / row","Products / run"),
        ("INT8 DOT2","1,024","1,024","16","1,048,576"),
        ("BF16","1,024","3,072","32","3,145,728"),
        ("INT8 DOT2","896","896","14","802,816")],h=24.6)
    two(525,("Arithmetic check","An independent scalar calculation verifies all 4,992 distinct outputs, repeated across 18 schedules per shape. Integer-valued BF16 inputs keep these sums exactly representable in FP32."),
        ("Schedule check","A queue model predicts cyclic bank grants. The host checks group counts, cycles, accepted and denied requests, and a fingerprint of the ordered winners for each active core."))
    panel(680,"What the cycle model omits","Each core can request one word per model cycle. A granted B read immediately updates the accumulator. Staging, pipeline delays, parity, dispatch, external traffic and communication between islands are excluded. Pages 7 and 8 measure the effect of host transfers on a single island.",93)
    end("SIMULATOR    /    sim/run.py    /    54 runs    /    89,856 output comparisons")


def scale():
    start(6,"Scaling","When doubling cores halves cycles","Keep the projection fixed and distribute its output rows across more islands. The elapsed count is set by the busiest island. The last group of rows can leave some cores waiting.")
    head(190,"Elapsed model cycles with consecutive lanes")
    records=[("Cores","1,024 × 1,024","1,024 × 3,072","896 × 896","896 speedup")]
    for cores in (8,16,32,64,128,256):
        counts=[next(z["cycles"] for z in v["rows"] if z["mapping"]=="spread_low" and z["cores"]==cores)
                for v in sim["cases"]]
        if cores==8: first=counts
        records.append([str(cores),*[f"{v:,}" for v in counts],f"{first[-1]/counts[-1]:.0f}×"])
    table(216,[73,113,113,102,108],records,h=22.8,emph=(6,))
    para(L,404,"At 256 cores the two balanced shapes take one thirty-second of the eight-core cycle count. For 896 outputs, half the cores handle four rows and half handle three. Four rows set the finish time, so the reduction is 28× and the useful row capacity is 87.5%.",limit=458)
    head(489,"Bank selection changes the result at fixed core count")
    bars(519,[("Lane pitch 1",25332,"25,332"),("Pitch 8, low bits",197364,"197,364"),("Pitch 8, XOR",25332,"25,332")],197364,"",284)
    txt(L,615,"BF16, 1,024 × 3,072 at 256 simulated cores. Units are modeled bank-service cycles.",9.2,"m")
    panel(662,"Why this particular stride matters","With a pitch of eight words, all lanes address the same low three bits. Mixing the next three bits into the bank index distributes these requests again. A different stride can undo the benefit. The baseline RTL uses low bits, so the preferred first intervention is a layout change.",104)
    end("MODEL RESULTS    /    sim/results.json    /    Staging and pipeline costs excluded")


def bridge():
    start(7,"Model validation","From bank service to RTL cycles","We replayed the same data in a complete eight-core RTL island. The cycle counts diverge because the simplified model can serve requests much faster than the pipeline generates them.")
    head(191,"Match the inputs, then compare the accounting")
    para(L,224,"Each workload contributes its first eight output rows and first two tiles. The first tile initializes the sum. The second reads it back and extends it. Ordinary host reads verify all 384 intermediate and final words across the repeated configurations.",limit=283)
    table(299,[203,98,105,103],[
        ("Phase, two private tiles","Pitch 1","Pitch 8","Pitch 8, XOR"),
        ("Modeled bank service","131","1,027","131"),
        ("RTL issue through fence","714","1,082","714"),
        ("RTL host writes","5,120","5,120","5,120"),
        ("RTL readback","80","80","80"),
        ("RTL total","5,914","6,282","5,914")],h=24,emph=(5,))
    txt(L,466,"The first row is a separate estimate. The RTL total is the sum of the next three rows.",9.2,"m")
    two(511,("The bank model","For one tile the lanes make 512 operand reads and eight stores. Consecutive lanes take 65 model cycles. A pitch of eight takes 513. A seeded second tile adds one cycle in either layout."),
        ("The RTL experiment","The baseline accepts one host transaction at a time. Eight descriptors arrive in sequence. Pipeline and handshake delays space out reads, reducing the overlap that created severe bank contention."))
    panel(667,"What remains of the modeled improvement?","For the private pitch-eight case, enabling XOR reduces the issue-to-fence interval by 34.01%. Once host writes and readback are included, the reduction shrinks to 5.86%. The XOR test uses a temporary RTL variant. The unmodified design matches it at pitch one.",100)
    end("CROSS-CHECK    /    bridge/tile.sv    /    48 RTL tiles    /    Icarus 12 and 13")


def sharing():
    start(8,"Optimization","Send a shared input only once","Each output row has its own weights but reads the same input activation. Eight descriptors can all point to a single input vector. This is a software layout change on the existing RTL.")
    for i,(name,ab,sub) in enumerate([("Private inputs","8 × 32 input words","512 writes per tile"),("Shared input","1 × 32 input words","288 writes per tile")]):
        x=L+i*267
        txt(x,195,name,12.4,"b")
        block(x,211,242,38,ab,"",i==1)
        for j in range(8):
            xx=x+15+j*30.3
            arrow(xx,249,xx,268)
            rect(xx-13,269,26,26,.94,.18)
            txt(xx,286,str(j),9.2,"t",align="mid")
        txt(x+121,314,"8 rows × 32 private weights",9.6,"m",align="mid")
        txt(x+121,339,sub,12,"s",align="mid")
    head(385,"Two consecutive tiles at unit pitch")
    table(409,[169,105,105,130],[
        ("Measured phase","Private","Shared","Cycles saved"),
        ("Stage operands","5,120","2,880","2,240"),
        ("Submit and fence","714","714","0"),
        ("Read 16 words","80","80","0"),
        ("Complete test","5,914","3,674","2,240")],h=24,emph=(4,))
    para(L,563,"Each avoided input write saves five cycles. Removing 224 writes per tile therefore saves 2 × 224 × 5 = 2,240 cycles. No arithmetic issue or readback time changed. The 37.88% saving is relative to the already distributed private layout.",limit=620)
    panel(667,"When the change is safe","Use the same read-only activation vector for every row in the group. Keep output slots separate and fence before reusing storage. Independent prompts may have different activations. In that case the compiler must retain distinct input vectors.",95)
    end("LAYOUT    /    bridge/results.json    /    Includes data movement on the RTL host port")


def training():
    start(9,"Colab  /  Training","Training every layer on the A100","Two dense classifiers learn to recognize handwritten digits. We trained the weights and biases of all three layers. The largest network contains 4,349,962 parameters.")
    block(L,190,92,44,"64 inputs","8 × 8 pixels")
    arrow(L+92,212,L+116,212)
    block(L+116,190,123,44,"Linear + GELU","128 or 2,048 units")
    arrow(L+239,212,L+264,212)
    block(L+264,190,123,44,"Linear + GELU","Same width")
    arrow(L+387,212,L+411,212)
    block(L+411,190,98,44,"10 outputs","Digit scores",True)
    para(L,268,"We standardized 3,823 UCI Optdigits training examples with training statistics and held back 1,797 examples for testing. Each run used 20 epochs, batches of up to 256 and 300 AdamW updates. Two seeds pair the starting weights and shuffle order across precision modes.",limit=333)
    head(356,"Held-out results and training loop time")
    rows=[("Width","Seed","Mode","Correct","Accuracy","Train loss","Wall time")]
    for item in sorted(train,key=lambda v:(v["width"],v["seed"],-int(v["precision"]=="fp32"))):
        rows.append((f'{item["width"]:,}',str(item["seed"]),item["precision"].upper(),
                     f'{item["test"]["correct"]:,}',f'{100*item["test"]["accuracy"]:.2f}%',
                     f'{item["train"]["loss"]:.5f}',f'{item["wall_s"]*1000:.1f} ms'))
    table(379,[60,54,67,72,81,83,92],rows,h=21.5,emph=(7,8))
    txt(L,593,"BF16 uses automatic mixed precision. Parameters and AdamW state stay in FP32. TF32 was disabled.",9.1,"m")
    two(638,("Accuracy","The wider network adds eight or nine correct predictions per seed and precision. FP32 and BF16 counts differ by at most one. Equal counts do not guarantee identical predictions."),
        ("Execution time","BF16 took longer in every pair. These short eager PyTorch loops include host dispatch and optimizer work. Two seeds and a single GPU cannot establish a general precision ranking."))
    end("HOST TRAINING    /    training/results.json    /    2,400 measured updates")


def inference():
    start(10,"Colab  /  Inference","Five dense Qwen3 checkpoints","Google Colab assigned an NVIDIA A100-SXM4-40GB on all three G4 requests. We ran each verified BF16 checkpoint on the A100 in a separate process, one request at a time.")
    head(192,"Greedy generation with a fresh key/value cache")
    rows=[("Qwen3","Parameters","First token","Decode tok/s","Peak GiB","Exact")]
    for m in models:
        u=m["summary"]
        rows.append((m["model"].split("-")[-1], f'{m["parameters"]:,}',f'{u["median_ttft_ms"]:.2f} ms',
                     f'{u["decode_tokens_per_s"]:.2f}',f'{u["peak_bytes"]/2**30:.2f}',f'{u["correct"]} / 4'))
    table(216,[59,113,93,91,85,68],rows,h=24.2,emph=(4,5))
    para(L,390,"Time to first token is the median of 12 observations per model. The decode rate divides all tokens after the first by their total elapsed time, including end tokens. Peak memory is the maximum allocated by PyTorch during a measured case.",limit=455)
    head(486,"What the timing interval covers")
    two(527,("Included","A monotonic host clock spans model calls, greedy token selection and a blocking device read for every generated token. Each case runs three times after a short warm-up."),
        ("Excluded","The timer starts with the prompt already on the GPU. Downloads, verification, loading, tokenization and text decoding are outside it. Prompt lengths are 45, 75, 56 and 2,131 tokens."))
    panel(666,"Where the 40 GiB card runs out of space","The 14B run peaked at 28.13 GiB of allocated tensor memory. A 32B checkpoint would require 61.02 GiB for BF16 parameters alone. The A100 run skips that checkpoint before download. This protocol does not offload weights or quantize them.",99)
    end("HOST INFERENCE    /    inference/qwen3-*.json    /    Native PyTorch and SDPA")


def responses():
    start(11,"Interpretation","What did the models get wrong?","Each prompt asks for a specific answer format. The strict check requires the expected string after trimming outer whitespace and a valid stop token. Repetition checks stability, not generalization.")
    head(192,"Exact answers on the same four requests")
    rows=[("Checkpoint","Addition","Sort","Rule","Retrieval","Exact")]
    for m in models:
        rows.append((m["model"].split("/")[-1],*["Pass" if r["exact"] else "Miss" for r in m["rows"]],
                     str(m["summary"]["correct"])+" / 4"))
    table(218,[106,85,71,70,100,77],rows,h=24.5,emph=(4,))
    head(408,"Read the failed outputs before ranking models")
    table(433,[86,105,109,209],[
        ("Model","Request","Expected","Returned"),
        ("14B","Rule","yes","Yes."),
        ("1.7B","Addition","95","37+58=95"),
        ("4B","Retrieval","3528","3280"),
        ("0.6B","Retrieval","3528","0388")],h=22.2,left=(0,1,2,3))
    para(L,577,"The 14B model answered the rule correctly in meaning, but used a capital letter and punctuation. The smaller model gave the correct sum as an equation. The retrieval misses are different. They identify the wrong batch in a list of 160 warehouse records.",limit=630)
    panel(664,"What 60 measured generations can establish","The three repetitions returned identical token sequences within every model and prompt pair. Only four distinct prompts were used. A 4/4 result cannot establish an accuracy lead, and the 2,131-token lookup does not measure long-context scaling.",98)
    end("OUTPUTS    /    Exact match with a stop token    /    Batch size 1    /    Limit 40 tokens")


def limits():
    start(12,"Design implications","Memory capacity sets the next test","A successful 14B run on a 40 GiB host GPU tells us how large the workload is. To execute it on the proposed architecture we would need a path for off-chip weights, activations and cached keys and values.")
    head(191,"Weight volume versus the aggregate local data store")
    rows=[("Checkpoint","BF16 weights","512 KiB loads","One island holds")]
    for m in models:
        b=2*m["parameters"]
        rows.append((m["model"].split("/")[-1],f"{b/2**30:.2f} GiB",f"{math.ceil(b/524288):,}","16 KiB"))
    table(215,[133,125,124,127],rows,h=23.8,emph=(5,))
    para(L,390,"The table divides two bytes per distinct parameter by the aggregate SRAM capacity and rounds up. It is an optimistic storage ratio. A real program would reserve space for activations, partial sums and buffers, and could move the same weights repeatedly.",limit=446)
    head(484,"What would change the design decision?")
    two(522,("First, measure transfer overlap","Introduce a second buffer and a bounded stream of burst transfers. Compare the same tiles, with identical answers, while charging for stalls, padding, copies, fences and all external bytes."),
        ("Then, map a full block","Replay real weights through attention, normalization and a feed-forward block. Test cache updates and reduction accuracy. Include optimizer state and gradients before estimating training capacity."))
    panel(670,"Physical work remains open","R6 has no placed 32-island die, memory PHY, validated package, 2 nm timing model or power measurement. The nominal 576 GB target is outside this test. No MLPerf 405B result or cost advantage over Blackwell or Vera Rubin is established.",99)
    end("ENGINEERING LIMITS    /    Capacity illustration only    /    1 GiB = 2³⁰ bytes")


def replay():
    start(13,"Reproduction","Three ways to check the release","Begin with an unmodified archive. The default audit uses Python 3.11 or newer and its standard library. The RTL modes add Icarus Verilog and vvp. The notebook requires a CUDA runtime and network access.")
    head(189,"Run one command from the R6 directory")
    for j,(cmd,detail) in enumerate([
        ("python3 -B -S audit.py","Check manifests, source integrity, all host records, reference arithmetic and negative controls."),
        ("python3 -B -S audit.py --rtl","Also replay 8 and 24 cores, four broken designs and both one-island bank configurations."),
        ("python3 -B -S audit.py --full","Add live 64-core and 256-core runs. Elaborating the complete design can take several minutes.")]):
        y=215+65*j
        rect(L,y,D,24,.93)
        txt(L+9,y+16,cmd,9.5,"t")
        para(L,y+43,detail,D,size=9.6,lead=12.3,limit=y+58)
    head(437,"Repeat the device tests in a fresh Colab session")
    para(L,470,"Open X288-M12-R6-Colab.ipynb and select a G4 GPU. Check the assigned hardware before running. The A100 path skips 32B. The notebook uses temporary storage and public sources. It verifies the embedded scripts and checkpoint files, then exports a ZIP. Disconnect the runtime after saving the results.",limit=539)
    two(577,("Recorded host","NVIDIA A100-SXM4-40GB, compute capability 8.0. Driver 580.82.07. PyTorch 2.14.1+cu130, CuPy 14.0.1 and Transformers 5.24.1. Exact package versions are in host.json."),
        ("Reproducibility limits","The offline checks recompute deterministic values and validate timing summaries. They cannot authenticate the original host, retime a kernel or reproduce floating-point behavior on another GPU."))
    panel(693,"Keep new measurements separate","The output-free notebook is rebuilt by colab.py. Save new runs separately from the release. The evidence manifest covers the supplied files, including original response strings and raw timings.",78)
    end("REPLAY    /    audit.py    /    SHA256SUMS    /    X288-M12-R6-Colab.ipynb")


def sources():
    start(14,"Sources and provenance","Trace a number back to its source","Each stage has a separate program, input contract and record. The release includes the original measurements and the code used to reproduce the figures.")
    table(190,[137,180,192],[
        ("Evidence","Program","Record"),
        ("256-core circuit","rtl/tb.sv","rtl/results.json"),
        ("Projection scaling","sim/run.py","sim/results.json"),
        ("Matched RTL tiles","bridge/tile.sv","bridge/results.json"),
        ("Full training","training/run.py","training/results.json"),
        ("Qwen3 responses","inference/run.py","inference/qwen3-*.json"),
        ("Host details","colab.py","host.json")],h=25,left=(0,1,2))
    head(403,"External references and licenses")
    base="https://github.com/LuxuriantTech/X288"
    for j,(name,desc,url) in enumerate([
        ("R6 release","Reproducible archive, notebook, explorer, checksums and report",base+"/releases/tag/m12-r6"),
        ("R5 source","Eight-core dispatcher, mixed arithmetic and local memory",base+"/tree/c14481c5f31ceb00f72b48eec311e468950a755f/hardware/m12-r5"),
        ("IHP Open PDK","SG13G2 functional memory models, Apache License 2.0","https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26"),
        ("UCI Optdigits","E. Alpaydin and C. Kaynak, Optical Recognition of Handwritten Digits","https://doi.org/10.24432/C50P49"),
        ("Dataset license","CC BY 4.0, applicable to the source dataset","https://creativecommons.org/licenses/by/4.0/"),
        ("Qwen3","Official model family. Revisions and digests appear in inference/run.py.","https://huggingface.co/Qwen/Qwen3-14B"),
        ("PyTorch","Automatic mixed precision for the training comparison","https://docs.pytorch.org/docs/stable/amp.html"),
        ("CuPy","RawKernel interface used to compile and run the simulator","https://docs.cupy.dev/en/stable/reference/generated/cupy.RawKernel.html")]):
        y=438+27*j
        txt(L,y,name,9.6,"s",limit=116)
        line(L,y+2,L+fm.stringWidth(name,"s",9.6),y+2,.45)
        txt(L+123,y,desc,9.55,"r",limit=D-123)
        c.linkURL(url,(L,H-y-5,R,H-y+12),relative=0,thickness=0)
    panel(684,"Distribution","Original software and RTL are available under Apache License 2.0. The archive retains IHP notices and the IBM Plex font license. Model weights and account-specific notebook metadata are excluded. Consult NOTICE before redistribution.",82)
    end("X288   /   M12 R6    /    Hardware research prerelease    /    LuxuriantTech")


for render in (cover, design, contract, fabric, simulation, scale, bridge, sharing,
               training, inference, responses, limits, replay, sources):
    render()
c.save()
PDF.write_bytes(pdf_buffer.getvalue())
