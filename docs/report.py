"""Rebuild the eleven-page black-and-white engineering paper from the audited evidence."""

from statistics import median
import json
from book import Page, R, E, L, RGT, M

s = json.loads((E / "summary.json").read_bytes())
tim = s["timings"]
h = s["holdout"]
q = s["fidelity"]
batches = s["batch"]
deck = json.loads((E.parent / "holdout/records.json").read_bytes())
methods = ("w12", "v1", "w4", "w4reuse")
tags = dict(w12="W12", v1="W12 verified", w4="W4", w4reuse="W4 verified")
lengths = (128, 1024, 4096, 16384)


def rate(m):
    return h[m]["decode_tps"]


gain = 100 * (rate("v1") / rate("w12") - 1)
gap = 100 * (1 - rate("v1") / rate("w4"))


def station(n):
    return tim[f"station_{n}"]


a = station(1024)
short = tim["sky"]


def J(m):
    return median(a[m]["j_per_token"])


def W(m):
    return median(a[m]["watts"])


d = Page(
    R / "X288-v1.0-EN.pdf",
    "Ardoise X288 | Verified decoding on an NVIDIA GPU",
    11,
    "VERIFIED DECODING",
)


def stamp(y, left, right):
    d.text(L, y, left, 8.9, "c", 278)
    d.end(RGT, y, right, 8.9, "c", 226)


def pair(y, a, b, c, e):
    w = (M - 24) / 2
    d.note(y, a, b, L, w, 775)
    d.note(y, c, e, L + 24 + w, w, 775)


def top(n, section, title, subtitle, foot, size=27):
    d.top(f"{n:02d}   /   {section}", title, subtitle, foot, size)


def tab(y, widths, titles, rows, ht=24, fmt=None, bold=()):
    return d.table(
        y,
        widths + [M - sum(widths)],
        [titles] + rows,
        formats=fmt,
        ht=ht,
        s=10.1,
        header=9.0,
        emph=bold,
    )


def big(x, y, value, label, scope):
    d.text(x, y, value, 26.8, "h", 158)
    d.text(x, y + 21, label, 10.6, "b", 158)
    d.text(x, y + 37, scope, 9.3, "r", 158)


def bar(y, label, v, cap, unit="", solid=False, places=1):
    d.text(L, y + 3, label, 10.4, "b" if solid else "m", 111)
    d.box(163, y - 8, 292 * v / cap, 15, 0 if solid else 1, 1)
    d.end(RGT, y + 3, f"{v:,.{places}f}" + unit, 10.7, "b" if solid else "m", 92)


def down(x, y, h):
    d.arrow(x, y, x, y + h)


top(
    1,
    "Engineering report                           30 December 2026",
    "How close can W12 get to W4?",
    "X288 checks several possible next tokens with a single read of its 12-bit weights (W12). On 12 new passages it kept every W12 answer and closed part of the speed gap to four-bit weights (W4).",
    "Measured on one NVIDIA GeForce RTX 4070 Ti    /    Qwen3-0.6B    /    Single stream",
    28.3,
)
d.line(L, 194, RGT, lw=1)
big(L, 232, f"{rate('v1'):.1f}", "Decode tokens per second", "12 frozen input passages")
big(L + 174, 232, f"+{gain:.1f}%", "Speed gain over W12", "Same weights and cache")
big(L + 348, 232, f"{h['v1']['exact']} / 12", "Whole answers matched", "32 tokens each vs CPU FP32")
d.line(L, 292, RGT, lw=1)
d.sub(324, "Throughput depends on how much text repeats")
d.para(
    354,
    f"Verified W12 beat ordinary W4 on {h['v1']['wins_vs_w4']} of 12 new passages and on four repeated prompts. Across the new passages it was {gap:.1f}% slower than W4. Four-bit weights changed every complete answer relative to the CPU reference.",
    bottom=403,
)
stamp(438, "12 new passages   /   Decode tokens per second", "Higher is faster")
for i, m in enumerate(methods):
    bar(465 + 29 * i, tags[m], rate(m), rate("w4reuse"), " tok/s", m == "v1")
d.para(
    587,
    "“Verified” means the model checks several proposed positions in one pass. Each format checks its own predictions. Only W12 matched all 384 CPU tokens.",
    s=10.1,
    lead=14.1,
    bottom=615,
)
pair(
    650,
    "What runs today",
    "A CUDA implementation runs every model layer on the GeForce. A separate digital circuit selects the accepted token span in simulation. The circuit has no role in the measured GPU speed.",
    "What the comparison shows",
    "An independent B200 result remains faster on the short request. There is no matched Vera Rubin run. The X288 board is a design study and no X288 chip has been manufactured.",
)

top(
    2,
    "System architecture",
    "What runs on the NVIDIA GPU",
    "Python prepares the tensors and queues CUDA graphs. All 28 transformer layers run on the NVIDIA device. The host checks a short status record after each verification pass.",
    "Implementation    /    engine.py, native.py, reuse.cu, resident.cu, decode.cu and wide.py",
)
stamp(202, "Device data flow", "One model, multiple positions")
d.node(43, 222, 145, 44, "Prompt IDs", "Tokenized on host")
d.node(217, 222, 160, 44, "Prompt evaluation", "cuBLAS and cuDNN")
d.node(406, 222, 146, 44, "First output token", "Greedy selection")
d.arrow(188, 244, 217, 244)
d.arrow(377, 244, 406, 244)
down(479, 266, 25)
d.node(406, 291, 146, 47, "Suffix search", "Up to 24 earlier tokens")
d.node(217, 291, 160, 47, "Candidate positions", "2, 4 or 8 rows", True)
d.arrow(406, 314, 377, 314)
down(297, 338, 26)
d.node(43, 364, 145, 49, "Packed weights", "Shared across rows")
d.node(217, 364, 160, 49, "Grouped projections", "Q, K and V")
d.arrow(188, 389, 217, 389)
down(297, 413, 26)
d.node(217, 439, 160, 49, "Causal attention", "16 query and 8 KV heads")
d.node(43, 439, 145, 49, "Per-layer KV cache", "One limit per position")
d.arrow(188, 463, 217, 463)
down(297, 488, 26)
d.node(217, 514, 160, 47, "Residual and MLP", "RMS norm and SiLU")
d.line(217, 539, 200, 539, 1)
d.line(200, 539, 200, 401, 1)
d.arrow(200, 401, 217, 401)
d.text(86, 542, "28 layers", 10.6, "b", 99)
d.node(406, 514, 146, 47, "Output projection", "151,936 logits per row")
d.arrow(377, 537, 406, 537)
down(479, 561, 23)
d.node(406, 584, 146, 47, "Greedy choices", "First maximum per row")
d.node(217, 584, 160, 47, "Commit prefix", "Stop at first mismatch", True)
d.node(43, 584, 145, 47, "Visible output", "Clip at end marker")
d.arrow(406, 607, 377, 607)
d.arrow(217, 607, 188, 607)
d.line(296, 631, 296, 648, 1)
d.line(296, 648, 566, 648, 1)
d.line(566, 648, 566, 314, 1)
d.arrow(566, 314, 552, 314)
d.note(
    687,
    "What crosses the device boundary",
    "Each pass returns eight 32-bit status words, including the cursor and accepted count. The host schedules the next graph. Final token IDs return for text rendering. These transfers and waits are included in the verification timings.",
    bottom=774,
)

top(
    3,
    "Algorithm",
    "How a wrong guess gets rejected",
    "The verifier searches earlier input and generated text for the longest matching suffix. It proposes what came next. A model prediction decides each accepted position.",
    "Algorithm    /    replay.py independently reconstructs proposals from the committed history",
    26.3,
)
d.sub(203, "A four-position example")
d.para(
    234,
    "Suppose the committed history ends with “from the”. An earlier passage continued with “north gate today”. The target agrees on the first word only.",
    bottom=279,
)
stamp(301, "Illustration   /   Words stand in for token IDs", "Read from left to right")
for i, t in enumerate(("Proposed", "Predicted", "Committed")):
    y = 322 + i * 56
    d.text(L, y + 23, t, 10.5, "b", 83)
    for j, z in enumerate(
        [
            ["north", "gate", "today", "—"],
            ["north", "side", "road", "opens"],
            ["north", "side", "Discard", "Discard"],
        ][i]
    ):
        x = 139 + 104 * j
        ink = i == 2 and j < 2
        d.box(x, y, 98, 36, 0 if ink else 1, 0.8)
        d.mid(x + 49, y + 22, z, 10.6, "b" if ink else "m", 91, ink)
d.para(
    502,
    "The model accepts “north” and replaces “gate” with “side”. Predictions farther right depended on “gate”, so the decoder ignores them. It overwrites their cache positions before they can become visible.",
    bottom=560,
)
d.sub(590, "What keeps the result consistent")
pair(
    626,
    "One causal limit per row",
    "Every candidate attends only to earlier positions and itself. The decoder preserves the scalar W12 reduction order. It commits the matched span plus the first replacement, or a final bonus token if every guess agrees.",
    "A shorter pass after a miss",
    "For long outputs the first pass uses four positions, or two at 4,096 input tokens and above. A full match permits eight next time. At long contexts, four consecutive one-token advances trigger up to six scalar steps.",
)
d.link(
    L,
    774,
    "Prior method    /    Prompt lookup decoding",
    "https://github.com/apoorvumang/prompt-lookup-decoding",
    9.5,
    255,
)
d.link(
    322,
    774,
    "Leviathan et al.    /    ICML 2023",
    "https://proceedings.mlr.press/v202/leviathan23a.html",
    9.5,
    226,
)

top(
    4,
    "Primary evaluation",
    "Twelve previously unseen inputs",
    "The inputs were fixed before reference generation. Each contains 256 tokens. We generated 32 tokens per case. The first came from prompt evaluation and the remaining 31 were timed as decoding.",
    "Measured    /    holdout/inputs.json, holdout/records.json and results/run-10101.json through run-10103.json",
    25.8,
)
stamp(205, "Decode tokens per second   /   Three processes", "Calls = W12 verification passes")
rows = []
for name in deck:
    r = tim[name]
    rows.append(
        [name.replace("_", " ").capitalize()]
        + [f"{r[m]['decode_tps']:,.1f}" for m in methods]
        + [str(r["v1"]["calls"])]
    )
rows.append(["All passages"] + [f"{rate(m):,.1f}" for m in methods] + [str(h["v1"]["calls"])])
tab(
    220,
    [129, 67, 86, 67, 92],
    ["Passage", "W12", "W12 verified", "W4", "W4 verified", "Calls"],
    rows,
    ht=22.3,
    bold=(13,),
)
d.para(
    559,
    "The final row divides 372 decoded tokens by the sum of the twelve median decode times. This gives slower passages their full time cost. The method is the same for every column.",
    s=10.6,
    lead=14.6,
    bottom=606,
)
pair(
    649,
    "Where it worked best",
    f"Paper folding needed only {tim['paper_folding']['v1']['calls']} verification calls for 31 new tokens. It reached {tim['paper_folding']['v1']['decode_tps']:,.1f} tokens/s. Short deterministic patterns give the verifier long runs of correct guesses.",
    "Where it helped least",
    f"Community radio needed {tim['community_radio']['v1']['calls']} calls. Its verified rate was {tim['community_radio']['v1']['decode_tps']:.1f} tokens/s against {tim['community_radio']['w4']['decode_tps']:.1f} for ordinary W4. Neither this suite nor the repeated test represents all applications.",
)


top(
    5,
    "Repetition and context",
    "When the input supplies the answer",
    "The earlier station test repeats a weather-record paragraph and asks for a description. The model often continues the same passage. This favors an algorithm that can reuse previous text.",
    "Measured    /    study.py, timing_ids    ·    65 output IDs per request, including the first token",
    25.2,
)
stamp(204, "Decode speed   /   Tokens per second", "One prompt per length")
tab(
    220,
    [102, 84, 108, 87],
    ["Input tokens", "W12", "W12 verified", "W4", "W4 verified"],
    [[f"{n:,}"] + [f"{station(n)[m]['decode_tps']:,.1f}" for m in methods] for n in lengths],
    ht=26.4,
    bold=(2,),
)
d.sub(394, "How much time a complete request takes")
tab(
    423,
    [102, 84, 108, 87],
    ["Input tokens", "W12 · ms", "W12 verified · ms", "W4 · ms", "W4 verified · ms"],
    [[f"{n:,}"] + [f"{station(n)[m]['wall_us'] / 1000:,.1f}" for m in methods] for n in lengths],
    ht=25,
    bold=(2,),
)
d.para(
    578,
    "Wall time includes input upload, prompt evaluation, 64 additional token decisions and returning the IDs. The model and graphs are already loaded. Text conversion, networking and request queues are outside the timer.",
    s=10.6,
    lead=14.6,
    bottom=632,
)
pair(
    668,
    "Reading the two controls",
    f"At 1,024 tokens, verified W12 beat ordinary W4 by {100 * (a['v1']['decode_tps'] / a['w4']['decode_tps'] - 1):.1f}%. When W4 also used the verifier it generated {a['w4reuse']['decode_tps']:,.1f} tokens/s, with different output IDs.",
    "Why the ranking can change",
    "Weight precision can change the generated text. If one continuation copies more of the input, its verifier can accept more tokens per pass. The measured rate includes this effect.",
)

top(
    6,
    "Fidelity",
    "Agreement is only one quality test",
    "We compared both weight formats with a CPU implementation in FP32, checked entire logit vectors against scalar GPU decoding and scored a separate retrieval task.",
    "Measured    /    fidelity.py, results/fidelity.json and both independent Transformers checks",
    26.6,
)
stamp(203, "Two independent CPU comparisons", "One checkpoint revision")
tab(
    222,
    [257, 123],
    ["Metric", "W12 verified", "W4 verified"],
    [
        [
            "Fixed-token top choices vs CPU",
            f"{q['w12kv8']['top1']} / 192",
            f"{q['w4kv6']['top1']} / 192",
        ],
        [
            "Mean KL from CPU, in nats",
            f"{q['w12kv8']['mean_kl']:.7f}",
            f"{q['w4kv6']['mean_kl']:.7f}",
        ],
        [
            "Entire 32-token streams vs CPU",
            f"{h['v1']['exact']} / 12",
            f"{h['w4reuse']['exact']} / 12",
        ],
        [
            "Sum of matching prefixes vs CPU",
            f"{h['v1']['common_prefix']} / 384",
            f"{h['w4reuse']['common_prefix']} / 384",
        ],
        ["64-token streams vs own scalar path", "48 / 48", "48 / 48"],
        ["Correct section letters", f"{s['lookup']['v1']} / 16", f"{s['lookup']['w4reuse']} / 16"],
    ],
    ht=25.8,
    bold=(3,),
)
d.sub(444, "What the bit comparison established")
d.para(
    475,
    "For each format, widths two, four and eight reproduced every scalar logit bit on 192 teacher-forced rows. Each set contained 29,171,712 values, including the first prediction after prefill. The CPU comparison uses the same fixed input tokens at each step.",
    bottom=539,
)
d.para(
    562,
    "In free generation a changed prediction alters the next input. We therefore count whole matching streams and the number of matching tokens before the first difference. We also tested a dynamic width and a fixed width of two, four or eight on twelve longer generations.",
    s=10.6,
    lead=14.8,
    bottom=624,
)
d.note(
    666,
    "A failure the numerical comparison did not catch",
    "Given a list of 12 or 64 crates, the model had to return one section letter. Every GPU method and CPU Transformers solved just 1 of 16 cases. Verified W12 reproduced all 16 visible CPU responses, including wrong letters and extra text. Faithful decoding cannot repair model errors.",
    bottom=774,
)

top(
    7,
    "Energy and latency",
    "Fewer joules, higher power",
    "The GPU used more power during the faster W12 run. Finishing each repeated request sooner still reduced energy per output. The distinction matters for cooling and supply sizing.",
    "Measured    /    NVML device energy, 12 resident-model requests per window and three windows per path",
    27,
)
stamp(204, "Station prompt   /   1,024 input tokens", "GPU joules per output token")
for i, m in enumerate(methods):
    bar(237 + i * 30, tags[m], J(m), max(J(k) for k in methods), " J", m == "v1", 3)
tab(
    383,
    [141, 76, 76, 76],
    ["Method", "Run 1 · J", "Run 2 · J", "Run 3 · J", "Mean power¹"],
    [[tags[m]] + [f"{x:.3f}" for x in a[m]["j_per_token"]] + [f"{W(m):.1f} W"] for m in methods],
    ht=24.2,
    bold=(2,),
)
d.para(
    530,
    "¹ The last column gives the median of three window averages. Each window contains 780 outputs, including one first token per request. We divided the counter change by 780 to obtain joules per output.",
    s=10.3,
    lead=14.4,
    bottom=576,
)
d.sub(605, "What changed relative to scalar W12")
d.para(
    636,
    f"Median energy fell by {100 * (1 - J('v1') / J('w12')):.1f}%. Mean device power rose from {W('w12'):.1f} to {W('v1'):.1f} W. The timer includes graph launches and waits. The GPU counter includes desktop activity with no idle subtraction.",
    bottom=689,
)
d.para(
    717,
    "This energy experiment applies only to the repeated prompt. It does not cover the twelve new passages. CPU, storage, network and cooling power require separate measurement before making a system-level claim.",
    s=10.5,
    lead=14.6,
    bottom=778,
)

top(
    8,
    "Concurrent requests",
    "Eight streams share a weight read",
    "A second use of the same kernel processes independent requests in parallel. The streams advance together. Each uses its own token history and attention cache and receives one token per step.",
    "Measured    /    batch.py and results/batch.json    ·    Eight fixed inputs, five full passes per group size",
    26,
)
stamp(204, "Aggregate W12 decode throughput", "Eight requests in each pass")
for i, b in enumerate(("1", "2", "4", "8")):
    bar(
        235 + i * 29,
        b + " stream" + ("s" if b != "1" else ""),
        batches[b]["w12kv8"]["aggregate_tps"],
        batches["8"]["w12kv8"]["aggregate_tps"],
        " tok/s",
        b == "8",
    )
tab(
    384,
    [100, 105, 107, 94],
    ["Group size", "W12 total", "W12 per stream", "W4 total", "W4 per stream"],
    [
        [b]
        + [
            f"{batches[b][m][k]:,.1f}"
            for m in ("w12kv8", "w4kv6")
            for k in ("aggregate_tps", "per_stream_tps")
        ]
        for b in ("1", "2", "4", "8")
    ],
    ht=26,
    bold=(4,),
)
d.para(
    545,
    "The table reports decoded tokens/s. Per-stream throughput is aggregate throughput divided by the number of concurrent requests. It excludes prefill. Each run used the first eight frozen prompts in file order.",
    s=10.6,
    lead=14.6,
    bottom=598,
)
pair(
    633,
    "A capacity trade-off",
    f"Eight streams delivered {batches['8']['w12kv8']['aggregate_tps'] / batches['1']['w12kv8']['aggregate_tps']:.2f}× the W12 throughput of one stream. Each averaged {batches['8']['w12kv8']['per_stream_tps']:.1f} tokens/s. All streams reproduced their own 32 scalar output IDs at every tested width.",
    "What was measured",
    "Prompts were loaded sequentially before grouped decoding. Each trial processed 248 decode positions. This test has no admission queue or continuous batching. It cannot predict server tail latency.",
)
d.text(
    L,
    774,
    "Grouped decoding and prompt lookup were measured separately. Their speed ratios cannot be multiplied.",
    9.35,
    "m",
    M,
)


top(
    9,
    "External performance",
    "A public Blackwell result is faster",
    "A public B200 experiment evaluated Qwen3-0.6B with a 23-token prompt and 128 generated tokens. Our best local time on that convention remained above the published result.",
    "External reference    /    Independent B200 study    ·    Local sky prompt in three run files",
    24.2,
)
stamp(204, "One request including the prompt", "Lower is faster")
b200 = 825
tab(
    220,
    [187, 99, 117],
    ["System", "Request · ms", "µs per step", "Time ratio"],
    [["B200 · FP16¹", "123.75", "825", "1.00×"]]
    + [
        [
            label,
            f"{short[m]['wall_us'] / 1000:.2f}",
            f"{short[m]['wall_us'] / 150:,.0f}",
            f"{short[m]['wall_us'] / 150 / b200:.2f}×",
        ]
        for m, label in (
            ("w12", "4070 Ti · W12"),
            ("v1", "4070 Ti · W12 verified"),
            ("w4", "4070 Ti · W4 / cuDNN"),
        )
    ],
    ht=26.5,
    bold=(3,),
)
d.para(
    377,
    "¹ The public report gives 825 microseconds per step. The inferred request time multiplies that by 150. Our wall time includes the upload, prompt, 127 subsequent calls or their verified equivalents, and final read.",
    s=10.4,
    lead=14.5,
    bottom=428,
)
d.link(
    L,
    448,
    "Public B200 measurements and implementation notes",
    "https://github.com/emmanuelalo52/Qwen3-0.6B-megakernel-on-Blackwell/blob/main/megakernel_dynamic/README.md",
    10.2,
)
d.link(
    L,
    470,
    "Published timing script and input convention",
    "https://github.com/emmanuelalo52/Qwen3-0.6B-megakernel-on-Blackwell/blob/main/megakernel_dynamic/test_dps.py",
    10.2,
)
d.sub(514, "What this comparison can establish")
d.para(
    545,
    "Both trials divide total time by 23 − 1 + 128 = 150. They run through the end marker to keep the horizon fixed. The local W12 answer reached that marker at output 40. Precision, hardware, kernels and exact timing boundaries differ. A direct comparison requires the same hardware and timing protocol.",
    s=10.8,
    lead=15,
    bottom=608,
)
d.note(
    644,
    "Vera Rubin and the rack targets",
    "No Rubin system was tested. A single 0.6B stream cannot validate 50,000 output tokens/s on Llama 3.1 405B, a 120 kW rack limit or a 30% cost reduction. Those targets require matching load, accuracy, latency and system boundaries, measured AC power and equivalent quotes.",
    bottom=735,
)
d.link(
    L,
    761,
    "NVIDIA Vera Rubin NVL72",
    "https://www.nvidia.com/en-us/data-center/vera-rubin-nvl72/",
    9.7,
    218,
)
d.link(
    311,
    761,
    "MLCommons inference benchmarks",
    "https://docs.mlcommons.org/inference/index_gh/",
    9.7,
    239,
)

top(
    10,
    "Digital design",
    "Which tokens can leave the chip?",
    "A separate SystemVerilog circuit compares proposals with predictions and selects the valid output span. It models one decision at the end of a pass. It runs in simulation.",
    "Hardware study    /    rtl/x288_commit.sv, rtl/x288_w12.sv and hardware/blocks",
    26.6,
)
stamp(204, "Commit logic   /   Up to eight predictions", "18 bits per token ID")
d.node(43, 223, 142, 44, "Proposals", "Seven IDs")
d.node(43, 290, 142, 44, "Predictions", "Eight IDs")
d.node(216, 256, 158, 46, "Prefix comparison", "First mismatch included", True)
d.node(409, 256, 143, 46, "Output", "IDs, mask and count")
d.line(185, 245, 200, 245, 1)
d.line(200, 245, 200, 270, 1)
d.arrow(200, 270, 216, 270)
d.line(185, 312, 200, 312, 1)
d.line(200, 312, 200, 289, 1)
d.arrow(200, 289, 216, 289)
d.arrow(374, 279, 409, 279)
d.para(
    368,
    "The width and remaining horizon bound the mask. A zero horizon or unsupported width raises a fault and returns no output. Upstream logic must validate token IDs and ensure that attention respected the causal order.",
    s=10.5,
    lead=14.8,
    bottom=415,
)
c = s["hardware"]["commit"]
tab(
    442,
    [240],
    ["Simulation or synthesis", "Recorded outcome"],
    [
        ["Legal comparison masks and horizons", f"{c['masks']:,} cases"],
        ["Invalid width or empty horizon", f"{c['invalid']:,} rejected inputs"],
        ["Reconstructed blocks from the first run", f"{c['replayed']:,} replays"],
        ["Generic logic after synthesis", f"{c['generic_cells']:,} cells before physical mapping"],
        ["Separate W12 unpacker", "4,096 codes and 282 sampled tiles"],
    ],
    fmt="ll",
    ht=22.8,
)
pair(
    626,
    "Earlier experiments",
    "The archive includes 46 exploratory RTL files and a lookup header. All 58 selected configurations elaborated in Icarus. The largest arrays used reduced dimensions. This checks connectivity and syntax.",
    "Physical board status",
    "The P06 reference includes 25 electrical sheets and editable KiCad files. Connector mismatch, component height, input protection and the accelerator package remain unresolved. Do not fabricate or power the board.",
)
d.text(
    L,
    774,
    "Cell counts provide no clock frequency, die area, physical timing guarantee or measured power.",
    9.45,
    "m",
    M,
)

top(
    11,
    "Evidence and reproduction",
    "How to reproduce the measurements",
    "The public package contains the CUDA implementation, measured token streams, reference scripts, test fixtures and design sources. The model weights and GPU libraries are separate.",
    "Ardoise X288    /    Version 1.0    ·    Reproduction notes and source links",
    24.4,
)
d.sub(205, "01    Audit the evidence without a GPU")
d.text(L, 237, "python -B -S audit.py --manifest", 10.7, "c", M)
d.text(L, 258, "python -B -S test_x288.py", 10.7, "c", M)
d.para(
    286,
    "Run these commands at the release root. The audit reconstructs all proposal lengths and acceptance decisions from the token histories. It checks hashes and computes the published tables. The tests include altered records and invalid token sequences.",
    s=10.7,
    lead=14.6,
    bottom=339,
)
d.sub(374, "02    Repeat the measurements")
d.para(
    404,
    "The original machine used Windows, Python 3.14.11, driver 621.47, NVRTC 12.9, cuBLAS 12.9.1.4 and cuDNN 9.29.0. The execution guide describes dependency isolation, the pinned Qwen revision and the two independent CPU checks.",
    s=10.7,
    lead=14.8,
    bottom=457,
)
d.para(
    474,
    "Three fresh processes shuffled methods within rounds. We used five trials per process on the repeated prompts, three at 16,384 tokens, three per frozen passage and five on the short test. We first took a median within each process, then a median across processes.",
    s=10.7,
    lead=14.8,
    bottom=535,
)
d.sub(568, "03    Inspect the source and constraints")
d.link(L, 600, "Public repository and artifacts", "https://github.com/LuxuriantTech/X288", 9.9, 250)
d.link(
    311,
    600,
    "Pinned Qwen3-0.6B checkpoint",
    "https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca",
    9.9,
    239,
)
d.link(L, 626, "NVIDIA cuBLAS library", "https://docs.nvidia.com/cuda/cublas/index.html", 9.9, 243)
d.link(
    311,
    626,
    "NVML energy counter",
    "https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html",
    9.9,
    239,
)
d.note(
    674,
    "The next useful comparison",
    "Run both implementations on the same Blackwell machine. Save the prompt IDs, output IDs, request latencies, active clocks and energy. Keep ordinary text, repeated text and concurrent traffic separate. Then repeat on Rubin with a native baseline and the same quality requirements.",
    bottom=779,
)
if not d.endpage():
    raise SystemExit("Layout check failed")
