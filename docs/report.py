"""Build the monochrome v2.3 report from independently audited release data."""

import json
from book import Page, E, R, L, RGT, M

data = json.loads((E / "summary-2.3.json").read_bytes())
perf = data["perf"]
sizes = ("0.6B", "1.7B", "4B", "8B")
eight = perf["8B"]
big = eight["methods"]
ctl = big["vector"]
new = big["nova"]
long = data["long"]
project = "https://github.com/LuxuriantTech/X288"
tree = project + "/blob/v2.3.0/"
d = Page(
    R / "X288-v2.3.0-EN.pdf",
    "X288 v2.3.0 | Verified decoding on Qwen3-8B",
    11,
    "ENGINEERING REPORT",
)


def rate(n):
    return f"{n:,.2f}"


def pct(n):
    return f"{n:+.2f}%"


def diff(size):
    return perf[size]["comparisons"]["nova_vs_vector"]


def pair(size):
    row = perf[size]["methods"]
    return row["vector"], row["nova"]


def tag(y, text):
    d.text(L, y, text.upper(), 9.2, "c", M)


def metric(x, y, w, big, label):
    d.text(x, y, big, 24.5, "h", w)
    d.text(x, y + 21, label, 9.3, "m", w)


def points(y, values):
    for i, (name, desc) in enumerate(values):
        d.text(L, y + 55 * i, name, 10.8, "b", 115)
        d.para(y + 55 * i, desc, L + 122, M - 122, 10.5, 14.4, bottom=y + 55 * i + 31)


def method_table(y, size):
    names = {
        "v1": "v1",
        "draft": "Draft only",
        "vector": "v2.2 W4 port" if size == "8B" else "v2.2",
        "nova": "v2.3",
    }
    methods = perf[size]["methods"]
    rows = [["Method", "Calls", "Decode ID/s", "Stream ID/s", "GPU J/ID", "p95 ms"]]
    for k in ("v1", "vector", "draft", "nova"):
        if k not in methods:
            continue
        row = methods[k]
        rows.append(
            [
                names[k],
                f"{row['dispatches']:,}",
                rate(row["tps"]),
                rate(row["wall_tps"]),
                f"{row['jpt']:.4f}",
                rate(row["p95_ms"]),
            ]
        )
    return d.table(y, [110, 59, 94, 94, 76, 76], rows, ht=24, emph=(len(rows) - 1,))


# 01
d.top(
    "01     /     Findings     /     30 December 2026",
    "X288 on Qwen3-8B",
    "The local CUDA service now supports 8B chat. We measured decoding speed and board energy per generated token on one GeForce RTX 4070 Ti.",
    "Sources   /   campaign23.py    +    results/summary-2.3.json",
    31,
)
d.line(L, 192, RGT, lw=1.1)
metric(L, 228, 167, rate(new["tps"]), "8B decode tokens per second")
metric(L + 180, 228, 159, pct(diff("8B")["speed_pct"]), "Change in decode speed")
metric(L + 346, 228, 163, pct(diff("8B")["energy_pct"]), "Change in GPU J/token")
d.line(L, 267, RGT, lw=1.1)
d.para(
    292,
    f"The earlier controller reached {rate(ctl['tps'])} tokens/s on the same W4 weights. "
    f"Board energy moved from {ctl['jpt']:.4f} to {new['jpt']:.4f} joules per output token. "
    "The comparator ports the v2.2 policy to the new 8B chat path. Both methods use the same attention cache.",
    bottom=354,
)
d.sub(377, "A like-for-like comparison at each size")
rows = [["Qwen3", "Weights", "Prompts", "Decode ID/s", "Speed", "GPU J/ID", "Energy"]]
for size in sizes:
    row = perf[size]
    z = row["methods"]["nova"]
    rows.append(
        [
            size,
            f"W{row['bits']}",
            row["cases"],
            rate(z["tps"]),
            pct(diff(size)["speed_pct"]),
            f"{z['jpt']:.4f}",
            pct(diff(size)["energy_pct"]),
        ]
    )
d.table(402, [63, 60, 55, 94, 76, 80, 81], rows, ht=26, emph=(4,))
d.para(
    554,
    "Percentages compare v2.3 against the matching v2.2 policy. The three smaller models use W12. "
    "Their figures cannot predict 8B speed or accuracy at a different precision.",
    s=10.4,
    lead=14.2,
    bottom=593,
)
d.sub(620, "What the measurements establish")
d.note(
    654,
    "Output checks",
    f"All {data['timed']:,} timed responses in the main study matched the greedy scalar output at the same precision. "
    f"The separate 256-token follow-up added {4 * long['cases']} matched 8B responses.",
    L,
    240,
)
d.note(
    654,
    "Scope",
    "These are single-stream software results on a commercial GPU. There is no fabricated X288 chip, MLPerf 405B result or direct test against an NVIDIA rack.",
    L + 265,
    244,
)

# 02
d.top(
    "02     /     Experimental design",
    "One workload, four checkpoints",
    "One complete rotation runs every selected method on identical prompts in identical order. The next rotation moves the first method to the end.",
    "Sources   /   holdout23.py    +    campaign23.py    +    meter.py",
    26,
)
tag(203, "01    /    Work per method and per rotation")
rows = [["Model", "Math", "Code", "Chat", "Methods", "Rounds", "Timed outputs"]]
for size in sizes:
    row = perf[size]
    ms = row["methods"]
    rows.append(
        [
            size,
            *[row["categories"][c]["cases"] for c in ("Math", "Coding", "Conversation")],
            len(ms),
            ms["nova"]["windows"],
            f"{sum(x['requests'] for x in ms.values()):,}",
        ]
    )
d.table(220, [68, 57, 57, 55, 79, 75, 118], rows, ht=24)
d.para(
    361,
    "We froze 128 English requests and checked their normalized text against 656 earlier prompts. "
    "The 8B check uses the first half of each category. The 1.7B and 4B checks use the first quarter. "
    "The same prompts recur across sizes.",
    s=10.7,
    lead=14.8,
    bottom=415,
)
d.sub(446, "Where the timers start and stop")
for x, w, t, desc, active in [
    (L, 114, "Load and warm", "outside timing", False),
    (L + 127, 104, "Prefill", "first ID", True),
    (L + 244, 137, "Decode", "remaining IDs", True),
    (L + 394, 115, "Read results", "final transfer", True),
]:
    d.node(x, 472, w, 48, t, desc, active)
for x in (L + 114, L + 231, L + 381):
    d.arrow(x + 1, 496, x + 12, 496)
d.line(L + 127, 535, RGT, 535, lw=1.2)
for x in (L + 127, RGT):
    d.line(x, 529, x, 540)
d.mid(L + 318, 553, "FULL REQUEST WINDOW   /   HOST CLOCK + GPU ENERGY", 8.6, "c", 381)
points(
    591,
    [
        (
            "Decode speed",
            "Sum the output IDs after the first token of each request. Divide by the time from the first status read to the last decode decision.",
        ),
        (
            "Stream speed",
            "Divide all generated IDs by the time for the complete warm window. This includes prefill and result reads. HTTP and tokenization are excluded.",
        ),
        (
            "Board energy",
            "Read the cumulative NVML counter at each window boundary. Divide the difference in joules by all output IDs, including end markers. No idle power is subtracted.",
        ),
    ],
)

# 03
d.top(
    "03     /     Controller architecture",
    "Propose, verify and commit",
    "The CUDA graph suggests likely continuations from accepted history. The model checks up to eight positions at once. A single remaining ID uses the scalar path.",
    "Sources   /   draft23.py    +    verify23.cu    +    reuse.cu    +    trace23.py",
)
d.node(164, 196, 267, 47, "Accepted history", "prompt + verified output", True)
d.arrow(297.5, 243, 297.5, 260)
d.node(164, 260, 267, 44, "Find the longest local match", "up to 24 IDs, most recent tie wins")
d.line(297.5, 304, 297.5, 324)
d.line(126, 324, 468, 324)
for x in (126, 297.5, 468):
    d.arrow(x, 324, x, 343)
for x, a, b in [
    (52, "2 or more IDs", "copy local sequence"),
    (223.5, "1 ID", "use support rule"),
    (394, "No match", "use table"),
]:
    d.node(x, 343, 148, 49, a, b)
for x in (126, 297.5, 468):
    d.line(x, 392, x, 412)
d.line(126, 412, 468, 412)
d.arrow(297.5, 412, 297.5, 430)
d.node(161, 430, 273, 48, "Verify 2, 4 or 8 positions", "same weights and greedy selection", True)
d.arrow(297.5, 478, 297.5, 496)
d.node(
    161, 496, 273, 48, "Commit the matching prefix", "include the first correction, drop the rest"
)
d.line(161, 520, 39, 520)
d.line(39, 520, 39, 219.5)
d.arrow(39, 219.5, 164, 219.5)
d.text(63, 506, "NEXT STEP", 8.1, "c", 89)
d.arrow(434, 520, 453, 520)
d.node(453, 496, 89, 48, "Stop", "EOS or limit")
d.sub(584, "How a one-token match earns an override")
d.para(
    617,
    "The table first looks for three accepted IDs, then two, then one. An override needs at least two IDs of context. The predicted next ID must have appeared at least three times and account for at least one third of the observations for that key. Otherwise the verifier keeps the local copy.",
    s=10.9,
    lead=15.3,
    bottom=679,
)
d.note(
    703,
    "Where the predictions come from",
    "The table has 29,101 rows from 592 earlier generations. Each row holds seven guesses. The table occupies 1,164,040 bytes and is built once, before the timed runs.",
)


# 04
d.top(
    "04     /     Execution path",
    "Inside the W4 verifier",
    "The 8B transformer stores four-bit weights in groups of 32. The input embedding and output vocabulary projection retain eight-bit weights. The two vocabulary matrices are separate.",
    "Sources   /   project23.cu    +    probe_project23.py    +    results/project23.json",
)
tag(201, "01    /    Work done by one lane of a 32-thread warp")
for x, t, u in [
    (43, "Packed weights", "8 signed codes"),
    (220, "Activations", "8 half values per ID"),
    (397, "Scale", "1 per 32 weights"),
]:
    d.node(x, 222, 155, 46, t, u)
d.arrow(120.5, 268, 120.5, 290)
d.node(43, 290, 155, 44, "Unpack signed pairs", "exact integer values")
d.arrow(297.5, 268, 297.5, 290)
d.arrow(198, 312, 220, 312)
d.node(220, 290, 155, 44, "Two dot products", "4 terms in each sum", True)
d.line(474.5, 268, 474.5, 388)
d.arrow(474.5, 388, 402, 388)
d.arrow(297.5, 334, 297.5, 365)
d.node(193, 365, 209, 46, "Scale and accumulate", "FP32, then warp reduction")
d.para(
    435,
    "Each lane reads one packed weight word and reuses it across candidate positions. Each position supplies a separate aligned activation vector. The final reduction preserves the reference order.",
    s=10.6,
    lead=14.5,
    bottom=484,
)
d.sub(509, "Device test on synthetic matrices")
rows = [["Projection", "Rows x columns", "2 positions", "4 positions", "8 positions"]]
for i, name in enumerate(("Query, key, value", "Attention output", "Gate and up", "Down")):
    sub = data["projections"][3 * i : 3 * i + 3]
    rows.append(
        [
            name,
            f"{sub[0]['m']:,} x {sub[0]['k']:,}",
            *[f"{x['baseline'] / x['aligned']:.2f}x" for x in sub],
        ]
    )
d.table(532, [117, 116, 92, 92, 92], rows, ht=24)
d.para(
    676,
    "Each ratio divides the original kernel time by the aligned kernel time. Values below 1.00 indicate a slowdown. Medians use eight rounds of 40 launches with FP16 output and reused buffers.",
    s=10.6,
    lead=14.5,
    bottom=720,
)
d.para(
    744,
    "All 24 full-buffer comparisons matched bit for bit across both FP16 and FP32 output tests. The microbenchmark reuses inputs more often than an entire model pass.",
    s=10.6,
    lead=14.5,
    bottom=781,
)

# 05
d.top(
    "05     /     Memory and latency",
    "The price of faster prefill",
    "A request starts by processing its prompt. X288 can keep restored matrices on the device so later prompts skip repeated unpacking. The cache holds model weights only.",
    "Sources   /   cache23.py    +    engine.py    +    results/traffic23-*.json",
)
tag(201, "01    /    Memory explicitly allocated by the engine")
rows = [["Model", "Packed MiB", "Engine MiB", "Extra MiB", "Matrices", "Prefill change"]]
for size in sizes:
    row = perf[size]
    a, b = pair(size)
    rows.append(
        [
            size,
            *[f"{row[k] / 1048576:,.1f}" for k in ("weight_bytes", "engine_bytes", "cache_bytes")],
            row["cache_matrices"],
            pct(100 * (b["mean_prefill_ms"] / a["mean_prefill_ms"] - 1)),
        ]
    )
d.table(220, [61, 87, 89, 82, 73, 117], rows, ht=25, emph=(4,))
d.para(
    369,
    "Engine memory includes packed weights, working buffers and the attention cache. Extra memory is the restored weight cache. These figures exclude library allocations, graphs, draft tables and display use. They do not measure peak VRAM.",
    s=10.6,
    lead=14.8,
    bottom=424,
)
d.sub(452, "Average time to produce the first token")
scale = max(max(r["mean_prefill_ms"] for r in pair(size)) for size in sizes)
for i, size in enumerate(sizes):
    a, b = pair(size)
    y = 481 + 40 * i
    d.text(L, y + 13, size, 10.5, "b", 43)
    for j, z in enumerate((a, b)):
        val = z["mean_prefill_ms"]
        d.box(L + 56, y + 13 * j, 310 * val / scale, 8, 1 if j == 0 else 0, 0.7)
        d.end(RGT, y + 8 + 13 * j, f"{val:.2f} ms", 9.4, "m", 94)
d.box(L + 57, 648, 13, 7, 1, 0.75)
d.text(L + 76, 655, "v2.2 policy", 9.4, "m")
d.box(L + 161, 648, 13, 7, 0, 0.75)
d.text(L + 180, 655, "v2.3", 9.4, "m")
d.note(
    692,
    "If VRAM is scarce",
    "The planner leaves 2 GiB of reported headroom at allocation time and admits up to 1 GiB of whole matrices. Use the draft policy to skip this extra cache. It retains the new guesses with the earlier projection kernels.",
)

# 06
d.top(
    "06     /     Measured throughput",
    "What changed the speed",
    "Draft only changes the proposals. The full path also caches prefill weights. For 8B it changes the W4 projection as well. Each row uses the same prompts within its model.",
    "Sources   /   audit23.py    +    results/traffic23-0.6B.json    +    results/traffic23-8B.json",
)
tag(199, "01    /    8B    /    64 prompts per rotation")
method_table(215, "8B")
tag(342, "02    /    0.6B    /    128 prompts per rotation")
method_table(357, "0.6B")
d.para(
    498,
    "Calls count decode dispatches per rotation. Stream rates include the first token, final transfer and host iteration. The last column gives the 95th percentile of request wall time, in milliseconds.",
    s=10.4,
    lead=14.5,
    bottom=549,
)
d.sub(575, "Decode speed change by request type")
rows = [["Model", "Coding", "Conversation", "Math", "All requests"]]
for size in sizes:
    per = []
    for category in ("Coding", "Conversation", "Math"):
        t = perf[size]["categories"][category]["tps"]
        per.append(pct(100 * (t["nova"] / t["vector"] - 1)))
    rows.append([size, *per, pct(diff(size)["speed_pct"])])
d.table(594, [76, 101, 130, 94, 108], rows, ht=24)
d.para(
    737,
    "All three categories use ordinary chat. The calculator runs separately. The aggregate divides the total number of decode IDs by total decode time, weighting longer answers more heavily.",
    s=10.4,
    lead=14.5,
    bottom=778,
)

# 07
d.top(
    "07     /     Energy",
    "What the board consumed",
    "Each energy reading covers one complete window of warm requests. The two endpoints come from the cumulative energy counter. Lower joules per output ID are better.",
    "Sources   /   meter.py    +    audit22.py    +    audit23.py",
)
tag(202, "01    /    Measured totals across all rotations of each method")
rows = [["Model", "Output IDs", "v2.2 kJ", "v2.3 kJ", "v2.2 J/ID", "v2.3 J/ID", "Change"]]
for size in sizes:
    a, b = pair(size)
    rows.append(
        [
            size,
            f"{b['tokens'] * b['windows']:,}",
            *(rate(z["energy_mj"] / 1e6) for z in (a, b)),
            *(f"{z['jpt']:.4f}" for z in (a, b)),
            pct(diff(size)["energy_pct"]),
        ]
    )
d.table(218, [53, 75, 72, 72, 80, 80, 77], rows, ht=25, emph=(4,))
d.para(
    366,
    "The output count is per method, including the first token and any end marker. The counter covers the whole GPU, including background activity. CPU, storage and power supply losses are outside the measurement.",
    s=10.6,
    lead=14.6,
    bottom=420,
)
d.sub(452, "Energy change in each paired round")
rows = [["Model", "Round 1", "Round 2", "Round 3", "Round 4", "Pooled*"]]
for size in sizes:
    cmp = diff(size)
    vals = [pct(v) for v in cmp["round_energy_pct"]]
    rows.append([size, *vals, *(["-"] * (4 - len(vals))), pct(cmp["energy_pct"])])
d.table(475, [59, 89, 89, 89, 89, 94], rows, ht=25)
d.para(
    622,
    "* The final column compares pooled joules per ID. Each method generates the same IDs in every rotation. A dash means the schedule did not include that round.",
    s=10.5,
    lead=14.5,
    bottom=668,
)
d.note(
    692,
    "What can move this number",
    "Temperature, frequencies, other GPU users and the order of the windows can change the reading. Rotating the order reduces one source of bias. With only two to four rounds, individual changes are more useful than a narrow confidence interval.",
)


# 08
d.top(
    "08     /     Robustness",
    "Do a few prompts dominate?",
    "A faster aggregate can hide an uneven result. We counted prompt-level wins and repeated the calculation after removing the three requests with the largest time savings.",
    "Sources   /   audit21.compare    +    audit23.py    +    long23.py",
    26,
)
tag(201, "01    /    Paired change in decode speed against the v2.2 policy")
rows = [["Model", "Faster prompts", "Full set", "95% interval", "Drop top three"]]
for size in sizes:
    z = diff(size)
    rows.append(
        [
            size,
            f"{z['faster']} / {z['total']}",
            pct(z["speed_pct"]),
            " to ".join(pct(v) for v in z["ci95"]),
            pct(z["without_top_three_pct"]),
        ]
    )
d.table(217, [61, 102, 79, 148, 119], rows, ht=25, emph=(4,))
d.para(
    368,
    "We averaged each request's decode time over rounds and resampled whole prompt pairs 2,000 times. The interval reflects variation across these prompts. It excludes device-to-device variation. The last column reruns the same ratio after the three exclusions.",
    s=10.6,
    lead=14.5,
    bottom=423,
)
d.sub(451, "8B follow-up with a 256-token limit")
d.para(
    480,
    f"Only {eight['eos']} of 64 responses reached an end marker in the original 8B study. We therefore reran the first four prompts per category with the service's full output budget. Natural stops rose from {long['early']} to {long['eos']} among those 12 prompts.",
    s=10.8,
    lead=14.8,
    bottom=534,
)
rows = [["Method", "Decode ID/s", "Stream ID/s", "GPU J/ID", "IDs per round"]]
for k in ("vector", "nova"):
    v = long["methods"][k]
    rows.append(
        [
            "v2.2 W4 port" if k == "vector" else "v2.3",
            rate(v["tps"]),
            rate(v["wall_tps"]),
            f"{v['jpt']:.4f}",
            f"{v['tokens']:,}",
        ]
    )
d.table(550, [103, 103, 103, 90, 110], rows, ht=25, emph=(2,))
z = long["comparisons"]["nova_vs_vector"]
d.para(
    651,
    f"Decode speed changed by {pct(z['speed_pct'])} and board energy per token by {pct(z['energy_pct'])}. "
    f"The scalar continuations agreed with the shorter runs through the first 48 IDs or the first stop on {long['matching_first_48']} of 12 prompts.",
    s=10.6,
    lead=14.5,
    bottom=706,
)
d.note(
    727,
    "Interpretation",
    "This exploratory check reuses prompts after we saw the truncation rate. Its two rounds do not provide an independent estimate for all longer conversations.",
    bottom=781,
)

# 09
d.top(
    "09     /     Answer quality",
    "Correct tokens and correct answers",
    "The verifier can reproduce an incorrect answer exactly. A separate arithmetic check measures whether a reply contains the requested integer in the requested format.",
    "Sources   /   coach22.py    +    holdout23.py    +    tokens23.py",
    24.2,
)
tag(198, "01    /    Exact integer answers on the math subset")
rows = [["Qwen3", "Cases", "Raw", "Assisted", "Gained", "Lost", "Rejected"]]
for item in data["math"]:
    rows.append(
        [item[k] for k in ("model", "cases", "previous", "assisted", "gained", "lost", "invalid")]
    )
d.table(216, [73, 63, 63, 86, 75, 60, 89], rows, ht=25, emph=(4,))
d.para(
    365,
    "Raw replies need a stop marker and an exact integer after whitespace trimming. Assisted replies use the earlier Coach22 prompt and a restricted calculator. A truncated or invalid expression counts as rejected. Rejections remain in the denominator.",
    s=10.6,
    lead=14.7,
    bottom=422,
)
d.sub(450, "What happened on the 8B model")
item = data["math"][-1]
d.para(
    480,
    f"The raw model returned {item['previous']} exact responses out of {item['cases']}. "
    "It often explained its work despite the instruction to return only an integer. A verbose reply can fail the test even when the reasoning is sound. Short budgets also cut some answers off.",
    s=10.8,
    lead=15,
    bottom=545,
)
d.para(
    560,
    f"With the same weights, the calculator route returned {item['assisted']} correct integers. "
    f"It rejected {item['invalid']} expressions and returned {item['cases'] - item['assisted'] - item['invalid']} incorrect integers. "
    "A valid expression can apply the wrong operation. Its longer prompt and evaluation cost are outside the ordinary chat timings.",
    s=10.8,
    lead=15,
    bottom=625,
)
d.sub(654, "Checks on every model")
d.note(
    688,
    "Sequence identity",
    "Each timed reply matches the same-precision scalar IDs. We repeated this comparison for the assisted prompts. Coding and conversation were not graded for usefulness.",
    L,
    241,
    bottom=782,
)
d.note(
    688,
    "Reproducible scoring",
    "The tokenizer check rebuilds the prompts and decodes the saved math IDs again. The standard-library audit verifies the traces and scores the saved text.",
    L + 265,
    244,
    bottom=782,
)

# 10
rtl = data["rtl"]
vectors = rtl["vectors"]
d.top(
    "10     /     Hardware boundary",
    "What can we test without a chip?",
    "Software measurements, logic simulation and physical measurements answer different questions. Only the first two are available for this release.",
    "Sources   /   rtl/x288_stop_commit.sv    +    rtl/check_stop23.py    +    results/commit23.json",
    25,
)
tag(200, "01    /    Three levels of evidence")
for i, (title, platform, scope) in enumerate(
    [
        ("CUDA software", "RTX 4070 Ti", "Speed and board energy"),
        ("Digital logic", "CPU simulator", "Selection and stopping"),
        ("Physical X288", "No chip available", "Power and clock unknown"),
    ]
):
    x = L + 174 * i
    d.node(x, 220, 161, 53, title, platform, i == 0)
    d.mid(x + 80.5, 294, scope, 9.3, "m", 159)
d.sub(335, "The block we simulated")
d.node(L, 360, 144, 53, "Candidate IDs", "up to seven guesses")
d.node(L, 431, 144, 53, "Model predictions", "up to eight IDs")
d.node(228, 395, 145, 54, "Selection logic", "match, stop, budget", True)
d.node(414, 395, 138, 54, "Committed IDs", "mask, count, stop")
d.line(187, 386, 207, 386)
d.line(207, 386, 207, 458)
d.line(187, 458, 207, 458)
d.arrow(207, 422, 228, 422)
d.arrow(373, 422, 414, 422)
d.para(
    511,
    "The simulator supplies input bits to a SystemVerilog module. The module keeps a matching prefix, includes the first replacement and stops at an end marker or budget. It cannot evaluate the transformer. Rejected lanes use dummy values where the GPU trace contains no prediction.",
    s=10.6,
    lead=14.6,
    bottom=565,
)
tag(594, "02    /    CPU simulation with Icarus Verilog 13.0")
rows = [
    ["Control patterns", "Invalid inputs", "Replayed decisions", "Passing comparisons"],
    [
        f"{vectors['patterns']:,}",
        f"{vectors['invalid']:,}",
        f"{sum(vectors['replayed'].values()):,}",
        f"{rtl['passed']:,}",
    ],
]
d.table(610, [123, 104, 141, 141], rows, ht=25, emph=(1,))
d.note(
    688,
    "What the proof covers",
    f"Yosys verified the outputs against a separate rule for all binary inputs to this one block. Generic synthesis produced {rtl['synthesis']['generic_cells']:,} logic cells. This gives no target clock, area or power figure. Those require a process and physical design. Actual values require hardware.",
)
# 11
d.top(
    "11     /     Reproduction",
    "From release to rerun",
    "The public archive includes CUDA source, the draft table builder, test prompts, raw records and the report generator. Model weights stay separate.",
    "Sources   /   REPRODUCE.md    +    docs/API.md    +    SHA256SUMS",
)
d.sub(202, "Verify the saved evidence")
d.box(L, 227, M, 68, 1, 0.75)
d.text(L + 14, 254, "python -B -S audit.py --manifest", 11.6, "c", M - 28)
d.text(L + 14, 277, "python -B -S peers/exllama/verify.py", 11.6, "c", M - 28)
d.para(
    320,
    "Run from a fresh release extraction with its original line endings. These commands use the Python standard library. The manifest checks file integrity. The auditors replay decisions and recompute metrics from the saved measurements.",
    s=10.7,
    lead=14.8,
    bottom=377,
)
d.sub(405, "Run another measurement")
points(
    440,
    [
        (
            "Environment",
            f"Windows x64, CPython 3.14.11, {data['device']}, driver {data['driver']}. Use the pinned dependencies and the four checkpoint revisions in the release.",
        ),
        (
            "Isolation",
            "Use a separate working copy. Verify model hashes first. Run one model per process, with other GPU work minimized. Preserve the historical training files.",
        ),
        (
            "Local API",
            "Select the 8B profile and start serve.py. The loopback service accepts one greedy request at a time. Six HTTP checks ran on 8B and six on 0.6B.",
        ),
    ],
)
d.sub(622, "Release files and sources")
for i, (label, path) in enumerate(
    [
        ("Tagged source and license", project + "/tree/v2.3.0"),
        ("Reproduction commands", tree + "REPRODUCE.md"),
        ("Benchmark protocol", tree + "docs/EXPERIMENT23.md"),
        ("CUDA projection", tree + "project23.cu"),
        ("Local chat API", tree + "docs/API.md"),
        ("Release downloads", project + "/releases/tag/v2.3.0"),
    ]
):
    d.link(L + (i % 2) * 265, 654 + i // 2 * 24, label, path, 10.4, 241)
d.para(
    740,
    "Ardoise X288 is an independent research project. The original software and SystemVerilog use Apache License 2.0. The historical PCB design remains unqualified for fabrication.",
    s=10.4,
    lead=14.5,
    bottom=779,
)
if not d.endpage():
    raise SystemExit(1)
