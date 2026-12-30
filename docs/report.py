"""Generate the English monochrome engineering report from the audited release data."""

import json
from book import Page, E, R, L, RGT, M

data = json.loads((E / "summary-2.1.json").read_bytes())
group = data["categories"]["All requests"]
metrics = group["methods"]
setup = data["setup"]
stream = data["serving"]["streams"]
math = data["math"]
energy = data["energy"]
long = data["serving"]["energy"]
repo = "https://github.com/LuxuriantTech/X288"
tree = repo + "/blob/v2.1.0/"
names = {
    "scalar": "Scalar",
    "v1": "v1 default in 2.0",
    "live": "LiveWidth",
    "adaptive": "New rule only",
    "bank": "X288 v2.1",
}
d = Page(
    R / "X288-v2.1.0-EN.pdf",
    "X288 v2.1.0 | Adaptive verification and arithmetic",
    8,
    "ENGINEERING REPORT",
)


def pct(item):
    return f"{item['speed_pct']:+.2f}%"


def change(a, b):
    return 100 * (b / a - 1)


def rate(a):
    return f"{a:.2f}"


def tag(y, t):
    d.text(L, y, t.upper(), 9.2, "c", M)


def rule(y):
    d.line(L, y, RGT, lw=0.6)


def metric(x, y, w, big, label):
    d.text(x, y, big, 25, "h", w)
    d.text(x, y + 21, label, 9.3, "m", w)


def ms(name):
    return stream[name]["pooled_ms"]


saving = 100 * (1 - ms("expanded") / ms("original"))

# 1 | Headline
d.top(
    "01    /    Findings                                     30 December 2026",
    "X288   /   Adaptive inference",
    "Reusing GPU work shortened repeat requests. A separate calculator option improved integer answers, with a higher generation cost.",
    "Ardoise X288   /   Software experiments on one NVIDIA GeForce RTX 4070 Ti",
    27,
)
d.line(L, 195, RGT, lw=1.5)
metric(L, 235, 154, rate(metrics["bank"]["tps"]), "Decode IDs/s   ·   0.6B")
metric(220, 235, 150, f"{saving:.1f}%", "Less time per call   ·   0.6B")
metric(402, 235, 150, f"{math[2]['assisted']} / 64", "Assisted answers   ·   4B")
rule(275)
d.note(
    308,
    "The biggest speed gain came between requests",
    f"The mean backend call fell from {ms('original'):.1f} to {ms('expanded'):.1f} ms across three runs of the same 128 requests. The engine now keeps eight prompt lengths and shares compatible decode graphs. This benefit depends on which lengths recur.",
    bottom=386,
)
d.note(
    411,
    "The older default remains a competitive control",
    f"Warm decode improved {pct(group['versus']['live'])} against LiveWidth. The difference from v1 was {pct(group['versus']['v1'])}, with a paired interval spanning zero. Every timed sequence matched scalar W12 on this device. These matches say nothing about whether an answer is true.",
    bottom=493,
)
d.note(
    518,
    "A model can choose the wrong calculation",
    "Qwen3-4B answered 29 of 64 questions correctly with the earlier examples. Four expression demonstrations and a bounded evaluator raised this to 41. The new route corrected 20 answers and lost eight. It remains optional.",
    bottom=595,
)
rule(619)
d.text(L, 645, "Inside this report", 13.8, "b")
for i, (a, b) in enumerate(
    [
        ("02   Runtime and controller", "05   Arithmetic results"),
        ("03   Warm decode and uncertainty", "06   Three model decisions"),
        ("04   Serving and graph reuse", "07   Energy  /  08   Verification"),
    ]
):
    d.text(L, 672 + 22 * i, a, 10.6, "m", 245)
    d.text(311, 672 + 22 * i, b, 10.6, "m", 240)
d.link(L, 760, "Open the release and supporting measurements", repo + "/releases/tag/v2.1.0")

# 2 | Architecture
d.top(
    "02    /    Execution path",
    "One decision per block",
    "A CPU controller selects a CUDA graph. The GPU checks a candidate sequence and returns the first correction, the new cursor and the match length.",
    "Source   /   controller.py, wide.py, live.py and reuse.cu   /   Trace C-07",
)
tag(201, "Single request   /   W12 weights   /   16-bit keys and 8-bit values")
d.node(L, 222, 141, 49, "Chat input", "Token IDs")
d.node(226, 222, 144, 49, "Prefill", "Per-length graph")
d.node(412, 222, 140, 49, "First token", "Initialize cursor")
d.arrow(184, 246, 226, 246)
d.arrow(370, 246, 412, 246)
d.arrow(482, 271, 482, 309)
d.node(412, 309, 140, 54, "Width controller", "1, 2, 4 or 8 lanes", True)
d.node(226, 309, 144, 54, "Decode bank", "Route and width")
d.node(L, 309, 141, 54, "Suffix draft", "Up to 24 matched IDs")
d.arrow(412, 336, 370, 336)
d.arrow(226, 336, 184, 336)
d.arrow(113, 363, 113, 402)
d.node(L, 402, 141, 54, "W12 verifier", "Causal predictions")
d.node(226, 402, 144, 54, "Commit", "Stop on mismatch")
d.node(412, 402, 140, 54, "Pinned status", "32 bytes to host")
d.arrow(184, 429, 226, 429)
d.arrow(370, 429, 412, 429)
d.arrow(482, 402, 482, 363)
d.text(490, 387, "Next", 8.6, "m")
d.line(298, 456, 298, 479, lw=1.05)
d.arrow(298, 479, 370, 479)
d.text(379, 483, "End marker or token limit", 9.6, "b", 171)
d.sub(520, "Six consecutive decisions from coding request C-07")
trace = json.loads((E / "speed-2.1.json").read_bytes())["rows"]["C-07"]["passes"][0]["bank"][
    "trace"
][:6]
d.table(
    540,
    [137, 62, 62, 62, 62, 62, 62],
    [
        ["Decision", 1, 2, 3, 4, 5, 6],
        ["Width"] + [x[0] for x in trace],
        ["Suffix length"] + [x[2] for x in trace],
        ["Committed IDs"] + [x[1] for x in trace],
    ],
    ht=25,
    emph=(3,),
)
d.para(
    665,
    "A full first block opens eight lanes. The next proposal fails immediately, so the model commits its correction and returns to four lanes. The first six decisions advance 13 IDs. A long suffix can still predict the wrong continuation.",
    s=11,
    lead=15.3,
)
d.para(
    733,
    "A scalar tail skips the draft. Shared graphs read the live cursor. The host waits on the CUDA stream before consuming the status words.",
    s=10.4,
    lead=14.5,
    f="m",
)

# 3 | Timings
d.top(
    "03    /    Performance",
    "Warm decoding is close to v1",
    "The comparison covers 128 single-user prompts, with 5,816 IDs after prefill per pass. The controller and the transfer change have separate controls.",
    "Source   /   results/speed-2.1.json   /   0.6B W12, batch one, 48-ID limit",
    26,
)
rows = [["Method", "IDs/s", "Calls", "Median ms", "p95 ms"]]
for k, v in metrics.items():
    rows.append(
        [names[k], rate(v["tps"]), f"{v['dispatches']:,}", rate(v["median_ms"]), rate(v["p95_ms"])]
    )
d.table(197, [158, 75, 78, 100, 98], rows, ht=24.5, emph=(5,))
d.para(
    365,
    "Calls count decode dispatches in one pass. Median and p95 cover complete warm requests. Decode rate excludes the first ID. Ten responses reached an end marker. The remainder used the entire generation budget.",
    s=10.5,
    lead=14.6,
)
d.sub(432, "Throughput change with the complete v2.1 path")
d.text(L, 466, "Baseline", 9.4, "b")
d.end(356, 466, "Change", 9.4, "b")
d.end(RGT, 466, "95% paired interval", 9.4, "b")
zero = 196
d.line(zero, 479, zero, 588, 0.55, [2, 2])
for i, k in enumerate(["scalar", "live", "v1", "adaptive"]):
    item = group["versus"][k]
    y = 495 + 28 * i
    lo, hi = item["ci95"]
    d.text(L, y, names[k], 10.3, "m", 131)
    d.line(zero + 4.5 * lo, y - 3, zero + 4.5 * hi, y - 3, 1.05)
    d.box(zero + 4.5 * item["speed_pct"] - 2.2, y - 5.2, 4.4, 4.4, 0, 0)
    d.end(356, y, pct(item), 10, "c")
    d.end(RGT, y, f"{lo:+.2f}%  to  {hi:+.2f}%", 10, "c")
rule(600)
d.para(
    623,
    "The rule alone reduced dispatches from 4,931 to 4,755 against LiveWidth. With the same transfer mechanism as v1, the new rule was 0.25% slower. Pinning the status copy added 0.45% relative to the rule alone.",
    s=10.9,
    lead=15.3,
)
d.note(
    696,
    "How to interpret the interval",
    "Each of 2,000 bootstrap draws resamples paired questions. Three rotated passes stay together. The scalar control ran once. This estimates variation across these prompts on one GPU. Timing changes on another system remain unknown.",
)


# 4 | Service
d.top(
    "04    /    Serving",
    "When prompt lengths recur",
    "Each configuration processes the same 128 questions in file order. The model stays resident. A new run starts with empty caches and runs one request at a time.",
    "Source   /   results/serving-2.1.json and results/speed-2.1.json   /   HTTP excluded",
)
tag(201, "Backend latency   /   milliseconds per request")
labels = {
    "original": "v1, two lengths",
    "shared": "Shared, two lengths",
    "expanded": "Shared, eight lengths",
}
for i, k in enumerate(labels):
    y = 239 + i * 38
    d.text(L, y, labels[k], 10.6, "m", 146)
    span = 264 * ms(k) / max(ms(key) for key in labels)
    d.box(201, y - 11, span, 13, 0 if i == 2 else 1, 0.85)
    d.end(RGT, y, f"{ms(k):.2f}", 11.2, "c", 68)
d.para(
    349,
    "The timed Python call includes tokenization, plan creation on misses, generation and text decoding. Timings exclude loading weights and HTTP. The bars show the mean over 384 calls for each configuration.",
    s=10.6,
    lead=14.9,
)
rows = [["Configuration", "Hits / 128", "Run 1 (s)", "Run 2 (s)", "Run 3 (s)"]]
for k in labels:
    v = stream[k]
    rows.append([labels[k], v["hits"]] + [rate(x) for x in v["seconds"]])
d.table(407, [156, 86, 89, 89, 89], rows, ht=25, emph=(3,))
d.note(
    540,
    "What a cache hit means",
    "An input with a recently seen length can use an existing prompt program. It still processes every token. The code stores no previous response for retrieval. Expanding the cache from two lengths to eight raised hits from 26 to 78 per stream.",
    bottom=609,
)
d.sub(644, "A separate test of 31 first-time lengths")
d.para(
    677,
    "With the smaller benchmark allocation, median program construction time fell from 59.38 to 53.74 ms. Including generation, median time fell from 164.36 to 163.91 ms. The combined path was quicker on 25 of the 31 paired cases.",
    s=11,
    lead=15.2,
)
d.para(
    739,
    "The length order, cache hit rate and timing variation all matter. These are measurements of one request stream on one consumer GPU.",
    s=10.4,
    lead=14.5,
    f="m",
)

# 5 | Accuracy
d.top(
    "05    /    Arithmetic",
    "More exact integer answers",
    "Each W12 model answered the same 64 English word problems in three ways. Only the assisted route evaluates a model-generated expression.",
    "Source   /   results/math-0.6B.json, math-1.7B.json and math-4B.json   /   576 generations",
)
rows = [["Qwen3", "Plain", "Examples", "Assisted", "Rejected", "Net gain"]]
for row in math:
    rows.append(
        [
            row["model"],
            row["plain"],
            row["examples"],
            row["assisted"],
            row["invalid"],
            f"+{row['assisted'] - row['examples']}",
        ]
    )
d.table(197, [85, 68, 95, 85, 91, 85], rows, ht=26, emph=(3,))
d.para(
    325,
    "The key must match the entire trimmed answer. Each rejected calculation counts as a miss. Net gain compares the assisted route with the earlier examples. The three model sizes share these questions, so their scores are related.",
    s=10.6,
    lead=14.8,
)
d.sub(393, "What changed for the 4B model")
for y, x, caption, value in [
    (431, L, "Newly correct", "20"),
    (431, 221, "Previously correct, lost", "8"),
    (431, 405, "Correct in both", "21"),
]:
    d.text(x, y + 12, value, 24, "h", 140)
    d.text(x, y + 31, caption, 9.7, "m", 148)
d.para(
    500,
    "The remaining 15 answers failed in both formats. On the assisted route, 17 expressions were rejected and six parsed successfully but returned a wrong number. The calculator guarantees exact arithmetic only for the expression it receives.",
    s=11,
    lead=15,
)
d.sub(574, "Time spent generating all 64 replies")
rows = [["Qwen3", "Plain (s)", "Examples (s)", "Assisted (s)", "Extra time (s)"]]
for row in math:
    times = [row["totals"][k]["wall_us"] / 1e6 for k in ("plain", "examples", "assisted")]
    rows.append([row["model"]] + [rate(t) for t in times] + [rate(times[2] - times[1])])
d.table(594, [83, 90, 111, 111, 114], rows, ht=23.5)
d.para(
    716,
    "Plain chat often explained the steps. Of 192 plain responses, 186 reached the 48-ID limit without an end marker. A zero strict score does not measure general math ability. These timings exclude the parser, tokenization and program construction.",
    s=10.7,
    lead=15,
)

# 6 | Examples
d.top(
    "06    /    Error analysis",
    "The number can hide a mistake",
    "Three Qwen3-4B records show what an exact-match score captures. The model supplies the expression. A local parser evaluates bounded rational arithmetic.",
    "Source   /   challenges.py, math_mode.py and results/math-4B.json   /   Original prompts abridged",
    25,
)
examples = [
    (
        "M-29",
        "A correct translation",
        "A lake fell from 200 cm to 188 cm. What was the percentage decrease?",
        "(200-188)/200*100",
        "6",
        "6",
        "The model used the initial level as the denominator. The earlier examples produced 16. The assisted result matches the key.",
    ),
    (
        "M-31",
        "The wrong quantity",
        "A farmer sold three quarters of 60 melons. How many did the farmer keep?",
        "60*(3/4)",
        "45",
        "15",
        "The expression correctly counts melons sold. The question asks for the remainder. Both routes returned 45.",
    ),
    (
        "M-07",
        "An accidental match",
        "A bus has 50 seats and 28 riders. Six leave and nine board. How many riders remain?",
        "50-28+9",
        "31",
        "31",
        "The expression uses seat capacity and omits the passengers who left. It happens to equal 28 − 6 + 9. The reported 41 correct answers include this case.",
    ),
]
for i, (key, title, q, expr, result, target, note) in enumerate(examples):
    y = 197 + 175 * i
    rule(y)
    d.text(L, y + 24, key, 10, "c", 58)
    d.text(106, y + 24, title, 13.4, "b", 446)
    d.para(y + 48, q, s=10.8, lead=14.7, bottom=y + 65)
    d.box(L, y + 78, M, 31, 0, 0)
    d.text(L + 10, y + 98, expr, 10.6, "c", 199, white=True)
    d.text(275, y + 98, "Returned  " + result, 10.3, "c", 132, white=True)
    d.text(427, y + 98, "Key  " + target, 10.3, "c", 111, white=True)
    d.para(y + 130, note, s=10.55, lead=14.4, bottom=y + 161)
rule(722)
d.para(
    746,
    "The service rejects truncated output. The parser accepts integers, parentheses and four operators. It rejects invalid syntax, division by zero and noninteger or negative results.",
    s=10.35,
    lead=14.4,
    f="m",
)


# 7 | Power
d.top(
    "07    /    Energy",
    "What the board counter saw",
    "Each window runs the same 12 passages and generates 32 IDs per passage. A follow-up repeats the set eight times per window. Measurement includes prompt processing.",
    "Source   /   NVML cumulative board energy   /   Three rotated windows per method",
)
tag(201, "Energy in joules per output ID   /   lower is better")
rows = [["Window", "Policy", "Run 1", "Run 2", "Run 3", "Median"]]
for label, source in [("384 IDs", energy), ("3,072 IDs", long)]:
    for k in ("v1", "live", "bank"):
        v = source[k]
        rows.append([label, names[k]] + [f"{x:.4f}" for x in v["windows"]] + [f"{v['jpt']:.4f}"])
d.table(225, [87, 126, 69, 69, 69, 89], rows, ht=26, emph=(3, 6))
d.note(
    445,
    "The first reading was unfavorable",
    f"The new path used {change(energy['v1']['jpt'], energy['bank']['jpt']):+.1f}% energy per output ID relative to v1 in the short test. Each window lasted less than a second. The three v1 readings varied from 0.3991 to 0.4551 J per ID. These values prompted a longer follow-up.",
    bottom=525,
)
d.note(
    551,
    "The second setup changed two things",
    f"The longer test measured a {change(long['v1']['jpt'], long['bank']['jpt']):+.1f}% difference relative to v1. The memory arena also grew from 512 to 2,320 positions to match the service. This limits what the two experiments can tell us about the source of the difference.",
    bottom=623,
)
d.sub(656, "No general energy claim")
d.para(
    690,
    "The counter covers the entire GPU, including any other work on the device. It excludes the CPU, system memory, storage, cooling and power conversion outside the board. Three windows per method on one PC cannot establish energy savings for a server or a rack.",
    s=11.2,
    lead=16,
)

# 8 | Reproduction
d.top(
    "08    /    Reproduction",
    "How to verify the evidence",
    "The release includes source code, raw timings, model replies, prompt IDs and verification traces. Model weights and proprietary runtimes must be obtained separately.",
    "Source   /   LuxuriantTech/X288   /   v2.1.0   /   Original software and RTL under Apache 2.0",
    26,
)
tag(200, "Test system   /   Windows x64   /   Driver " + str(data["driver"]))
d.para(
    229,
    "One GeForce RTX 4070 Ti with 12 GB of memory ran the CUDA inference tests. The release pins Qwen3 checkpoints, the tokenizer and the runtime dependencies. The 8B W4 measurements remain available in the v2.0 archive.",
    s=11,
    lead=15.4,
)
for i, (title, txt, link, url) in enumerate(
    [
        (
            "01    Recompute the published numbers",
            "From a clean source tree, run python -B -S audit.py --manifest. This checks the inventory and reconstructs scores, decisions, suffix matches, cache hits, and energy totals from local files.",
            "Read the offline verification steps",
            tree + "REPRODUCE.md",
        ),
        (
            "02    Inspect the model inputs and outputs",
            "Run tokens21.py with the pinned tokenizer. This re-encodes all 576 math prompts and 128 plain prompts and compares the recorded replies to their IDs. It requires no weights.",
            "Inspect the arithmetic scoring rules",
            tree + "docs/MATH.md",
        ),
        (
            "03    Measure a new system",
            "Run the GPU benchmarks sequentially in a separate copy. Preserve the original records and note the hardware, driver, runtime, precision and order. The questions are public now. Use a fresh set for future tuning.",
            "Read the performance protocol",
            tree + "docs/PERFORMANCE.md",
        ),
    ]
):
    y = 307 + 118 * i
    d.note(y, title, txt, bottom=y + 72)
    d.link(L, y + 86, link, url, s=9.7)
rule(652)
d.text(L, 682, "Hardware status", 13.3, "b")
d.para(
    707,
    "X288 here is experimental CUDA software running on NVIDIA hardware. Separate RTL and KiCad studies have no manufacturing qualification. No X288 silicon, MLPerf 405B result, Blackwell or Vera Rubin comparison, rack power figure or cost advantage has been established.",
    s=10.8,
    lead=15.5,
)
if not d.endpage():
    raise SystemExit("Layout verification failed")
