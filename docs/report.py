"""Build the English, black-and-white report from audited data using ReportLab 4.4.10."""

import json
from book import Page, R, E, L, RGT, M

s = json.loads((E / "summary.json").read_bytes())
live = s["live"]
cats = live["categories"]
allq = cats["All"]
perf = allq["methods"]
models = s["scale"]
raw = s["history"]
methods = ("scalar", "v1", "live")
labels = ("Scalar W12", "W12 v1", "W12 adaptive")
paper = Page(
    R / "X288-v2.0.0-EN.pdf", "X288 v2.0.0 | Where decoding saves time", 10, "INFERENCE STUDY"
)
d = paper


def top(k, section, title, under, source, size=27):
    d.top(f"{k:02d}   /   {section}", title, under, source, size)


def stamp(y, left, right):
    d.text(L, y, left, 9, "c", 278)
    d.end(RGT, y, right, 9, "c", 226)


def pair(y, a, b, c, e):
    w = (M - 24) / 2
    d.note(y, a, b, L, w, 775)
    d.note(y, c, e, L + 24 + w, w, 775)


def bars(y, entries, peak, label=112, step=31, fmt=".1f"):
    for i, (name, value, fill) in enumerate(entries):
        a = y + i * step
        d.text(L, a, name, 10, "m", label - 4)
        d.box(L + label, a - 9, (M - label - 74) * value / peak, 11, 0 if fill else 1, 1)
        d.end(RGT, a, f"{value:{fmt}}", 10.6, "c", 70)


def split3(y, items):
    for i, (number, title, hint) in enumerate(items):
        x = L + i * 174
        if i:
            d.line(x - 12, y - 21, x - 12, y + 43, lw=0.5)
        d.text(x, y, number, 27, "h", 158)
        d.text(x, y + 21, title, 10, "b", 157)
        d.text(x, y + 38, hint, 9.3, "r", 158)
    d.line(L, y + 55, RGT)


def words(key):
    return key.replace("_", " ").capitalize()


def tps(m):
    return perf[m]["tps"]


def pct(x):
    return f"{100 * x:.1f}%"


top(
    1,
    "Engineering report     /     30 December 2026",
    "Where decoding saves time",
    "The earlier width rule was fastest on 240 chat requests. A larger model made a bigger difference to answer quality than changing how many tokens the GPU checked at once.",
    "One GeForce RTX 4070 Ti    /    Windows x64    /    Batch size one",
)
d.line(L, 195, RGT, lw=1.2)
split3(
    236,
    [
        (f"{tps('v1'):.1f}", "Decode tokens per second", "W12 v1 on Qwen3-0.6B"),
        (
            "+" + pct(tps("v1") / tps("scalar") - 1),
            "Throughput over scalar",
            "Same inputs and stop rule",
        ),
        ("240 / 240", "Identical output sequences", "Compared with scalar W12"),
    ],
)
d.sub(329, "Which setting should serve requests?")
d.para(
    362,
    "Keep the v1 width rule as the default. The adaptive controller produced identical tokens and saved time over scalar decoding. It still trailed v1 by "
    + pct(1 - tps("live") / tps("v1"))
    + " on this mix. The API exposes both settings for further experiments.",
    bottom=421,
)
stamp(459, "Chat   /   Decode tokens per second", "Higher is better")
bars(494, [(k, tps(m), m == "v1") for k, m in zip(labels, methods)], 520)
d.para(
    600,
    f"All paths stopped at the first end marker or a limit of 48 output tokens. Only {allq['ended']} of {allq['cases']} requests reached an end marker. The reported rate describes this short output budget.",
    s=10.4,
    lead=14.3,
    bottom=654,
)
pair(
    689,
    "What worked",
    "On 16 storage questions, Qwen3-8B in W4 returned every exact label. The smaller 0.6B model returned just one.",
    "What remains unproven",
    "The measurements cover one NVIDIA GPU. There is no physical X288 processor, 405B benchmark or matched Rubin system.",
)

top(
    2,
    "Concentration",
    "Three passages supplied half the gain",
    "On the original twelve passages, three cases account for most of the time saved. The remaining nine still show a measurable benefit.",
    "Archived v1 runs 10101 to 10103    /    results/v1-times.json",
    25,
)
d.line(L, 194, RGT, lw=1.1)
split3(
    233,
    [
        (f"{raw['share'] * 100:.2f}%", "Share from the top three", "Ranked by time saved"),
        (
            f"{raw['top_us'] / 1000:.2f} ms",
            "Saved on those passages",
            f"Out of {raw['saved_us'] / 1e3:.2f} ms total",
        ),
        (f"{raw['tail_ratio']:.3f}x", "Other nine passages", "Pooled decode speedup"),
    ],
)
stamp(322, "Scalar W12 time minus v1 time", "Milliseconds per passage")
bars(
    348,
    [(words(k), v / 1e3, i < 3) for i, (k, v) in enumerate(raw["by_case"].items())],
    75,
    label=118,
    step=20.7,
    fmt=".2f",
)
d.sub(620, "Why the calculation matters")
d.para(
    650,
    "Each passage contributes 31 timed tokens. We take the median of three trials within each run and the median across three runs. We then subtract paired decode times. Averaging speed ratios would give the fastest cases disproportionate influence.",
    s=10.9,
    lead=14.5,
    bottom=700,
)
d.para(
    722,
    f"Across the 240 chat requests, the highest-saving quarter supplied {pct(live['concentration']['v1']['top_quarter'])} of v1 savings. Removing those 60 cases leaves a {live['concentration']['v1']['tail_quarter_ratio']:.3f}x pooled speedup. The input mix and termination rule changed, so the two shares describe separate experiments.",
    s=10.8,
    lead=14,
    bottom=778,
)

top(
    3,
    "Implementation",
    "How the verifier chooses a width",
    "A token suffix points to a possible continuation in the visible history. The model checks candidate positions under causal attention, then keeps only the valid prefix.",
    "Implementation    /    adaptive.py, live.py, wide.py, reuse.cu",
)
stamp(207, "One stream on the GPU", "One decision per block")
for x, t, u in [
    (43, "Input tokens", "Prompt and accepted IDs"),
    (224, "Candidate search", "Suffix of up to 24 IDs"),
    (405, "Verify in parallel", "One read per weight group"),
]:
    d.node(x, 230, 147, 55, t, u, black=x == 405)
d.arrow(190, 257.5, 224, 257.5)
d.arrow(371, 257.5, 405, 257.5)
d.arrow(478, 285, 478, 323)
d.node(405, 323, 147, 55, "Commit valid IDs", "Correct the first miss")
d.arrow(405, 350, 371, 350)
d.node(224, 323, 147, 55, "Observe acceptance", "Host reads 32 bytes", black=True)
d.arrow(224, 350, 190, 350)
d.node(43, 323, 147, 55, "Choose next width", "1, 2, 4 or 8 positions")
d.arrow(116, 323, 116, 285)
d.para(
    410,
    "A wrong proposal is replaced by the target model’s own prediction. All later trial rows are discarded. In chat mode the device also cuts the accepted block at the first end marker.",
    s=10.8,
    lead=14.5,
    bottom=459,
)
d.sub(488, "Two distinct adaptive experiments")
d.para(
    519,
    "The fixed-length pilot decays counts of successful proposals and trials. It starts at width two and can issue three scalar steps after repeated misses. The pilot lost to v1 on all three W12 checkpoints. It remains in the package as a separate experiment.",
    bottom=574,
)
d.para(
    601,
    "The chat controller begins at four. Each pass contributes 40% of its updated acceptance estimate. A high rate permits eight positions, a low rate narrows to two and four misses trigger a scalar step. No answer key or benchmark label enters this decision.",
    bottom=659,
)
w = live["widths"]
stamp(699, "Chat decisions by width", "Counts include scalar steps")
d.table(
    714,
    [128, 127, 127, 127],
    [["Width 1", "Width 2", "Width 4", "Width 8"], [f"{w[str(k)]:,}" for k in (1, 2, 4, 8)]],
    formats="mmmm",
    ht=25,
    emph=(1,),
)

top(
    4,
    "Model scaling",
    "Four Qwen3 sizes on one GPU",
    "We compiled the attention geometry, normalization width and feed-forward dimensions for each checkpoint. The largest model used four-bit matrices to fit the 12 GB card.",
    "Fixed generation    /    256 input IDs, 32 output IDs, 31 timed decode steps",
)
stamp(207, "Decode tokens per second", "Higher is better")
rows = [["Model", "Format", "Trials", "Scalar", "v1", "Pilot", "GiB"]]
for k, v in models.items():
    rows.append(
        [k.split("-")[0], f"W{v['bits']}", str(v["trials"])]
        + [f"{v['methods'][m]['decode_tps']:.1f}" for m in ("scalar", "v1", "v2")]
        + [f"{v['allocated'] / 2**30:.2f}"]
    )
d.table(222, [81, 68, 60, 78, 73, 78, 71], rows, ht=27, emph=(1, 5))
d.para(
    410,
    "Trials are per passage and method. The GiB column covers explicit engine allocations for 512 positions. It excludes the CUDA context, library internals and desktop use. The single 8B trial cannot establish a dependable advantage for the pilot.",
    s=10.6,
    lead=14.5,
    bottom=468,
)
d.sub(492, "The dimensions that changed")
d.table(
    514,
    [95, 84, 104, 101, 125],
    [
        ["Model", "Layers", "Hidden width", "Query heads", "FFN width"],
        ["0.6B", "28", "1,024", "16", "3,072"],
        ["1.7B", "28", "2,048", "16", "6,144"],
        ["4B", "36", "2,560", "32", "9,728"],
        ["8B", "36", "4,096", "32", "12,288"],
    ],
    ht=24,
)
pair(
    672,
    "What the loader checks",
    "Pinned assets, tensor dimensions and the model configuration must match. Sharded weights are expanded one layer at a time.",
    "What W4 means here",
    "Four-bit projections use eight-bit embedding and output matrices. The 8B model has separate input and output weights.",
)


top(
    5,
    "Realistic requests",
    "Where the adaptive rule helps",
    "The 240 requests cover Python and engineering questions, arithmetic and ordinary conversation. The engine produced the same 10,924 token IDs in each mode.",
    "One randomized pass per request and method    /    results/live.json",
)
stamp(208, "Decode tokens per second", "First output token excluded")
rows = [["Workload", "Cases", "Scalar", "v1", "Adaptive", "Ended"]]
for k in ["Coding", "Math", "Conversation", "All"]:
    z = cats[k]
    rows.append(
        [k, str(z["cases"])]
        + [f"{z['methods'][m]['tps']:.1f}" for m in methods]
        + [str(z["ended"])]
    )
d.table(223, [118, 62, 81, 78, 97, 73], rows, ht=27, emph=(4,))
d.para(
    385,
    "Ended counts requests that emitted an end marker. The remaining 218 stopped at the token limit. Coding benefited most from reusing earlier text. The 0.9 token/s difference between adaptive and v1 on conversation is too small to guide deployment.",
    s=10.6,
    lead=14.5,
    bottom=444,
)
d.sub(469, "What a caller waits for")
rows = [["Policy", "Median ms", "95th pct. ms", "Total seconds", "Request tok/s"]]
for label, m in zip(labels, methods):
    z = perf[m]
    rows.append(
        [
            label,
            f"{z['p50_ms']:.1f}",
            f"{z['p95_ms']:.1f}",
            f"{z['total_s']:.2f}",
            f"{z['request_tps']:.1f}",
        ]
    )
d.table(490, [125, 85, 91, 103, 105], rows, ht=26, emph=(2,))
d.para(
    618,
    "Request time starts with token IDs in memory. It includes uploading the prompt, computing the first token, checking for end markers and reading the output. It excludes tokenization, model loading, graph setup and HTTP.",
    s=10.8,
    lead=14.8,
    bottom=665,
)
ci = live["bootstrap"]["vs_v1"]
d.note(
    700,
    "How much uncertainty remains",
    f"Across 2,000 resamples of prompt families, the middle 95% of adaptive-to-v1 decode ratios spans {ci[0]:.3f}x to {ci[1]:.3f}x. This probes sensitivity to prompt mix. It cannot estimate variation across repeated runs or different machines.",
)

top(
    6,
    "Independent engines",
    "The same prompts, different runtimes",
    "All three implementations ran on the same GeForce RTX 4070 Ti. Each received the exact same 256 input IDs and generated 32 tokens without early stopping.",
    "Three timed trials per engine and prompt    /    peers, holdout and results",
)
base = models["0.6B-w12"]
peer = s["peers"]
stamp(211, "Request tokens per second", "Includes prompt processing")
bars(
    252,
    [
        ("X288 W12 v1", base["methods"]["v1"]["request_tps"], True),
        ("llama.cpp Q8_0", peer["llama.cpp"]["request_tps"], False),
        ("ExLlamaV3 FP16", peer["ExLlamaV3"]["request_tps"], False),
    ],
    460,
    label=122,
    step=34,
)
rows = [
    ["Implementation", "Weights", "CPU matches", "Timing boundary"],
    ["X288 v1 policy", "W12", "12 / 12", "In process, token IDs"],
    ["llama.cpp b13368", "Q8_0", "7 / 12", "Local HTTP round trip"],
    ["ExLlamaV3 1.7.6", "FP16", "11 / 12", "Python generation loop"],
]
d.table(368, [136, 76, 108, 189], rows, "lmmr", ht=26, emph=(1,))
d.para(
    501,
    "Each match requires all 32 IDs to equal the independent FP32 CPU result. For each engine we sum twelve median request times, then divide 384 tokens by that duration. The ExLlama appendix also reports the separate ratio pooled over every trial.",
    s=10.7,
    lead=14.7,
    bottom=548,
)
d.sub(587, "Why these bars cannot establish a hardware lead")
d.para(
    620,
    f"The llama.cpp server placed all 29 reported layers on the GPU. Its internal prompt and generation timers exclude HTTP and yield {peer['llama.cpp']['internal_tps']:.1f} tokens/s under the same aggregation. ExLlama used a low-level FP16 loop with a host transfer per sampled ID. Neither setup represents every configuration of its engine.",
    bottom=690,
)
d.para(
    718,
    "Precision, sampling overhead and cache layouts differ. A controlled kernel comparison would require a common precision, sampling path, synchronization boundary and quality target.",
    s=10.8,
    lead=14.5,
    bottom=766,
)

top(
    7,
    "Answer quality",
    "Can the model find a stored label?",
    "Each question asks for the section letter of one crate. The strict test accepts a single correct letter with no extra prose. A second test restricts the choice to A through H.",
    "Same sixteen questions at all four sizes    /    retrieval.py and results/find-*.json",
)
stamp(207, "Exact answers out of sixteen", "Black squares indicate correct answers")
for i, (k, z) in enumerate(s["retrieval"].items()):
    y = 245 + i * 35
    d.text(L, y, k + ("  W4" if k == "8B" else "  W12"), 11, "m", 78)
    for j in range(16):
        d.box(L + 105 + 20 * j, y - 11, 13, 13, 0 if j < z["exact"] else 1, 0.8)
    d.end(RGT, y, f"{z['exact']} / 16", 11, "c", 68)
d.sub(405, "Effect of restricting the output")
rows = [["Model", "12 records", "64 records", "Exact total", "Restricted"]]
for k, z in s["retrieval"].items():
    rows.append(
        [
            k,
            f"{z['short']} / 8",
            f"{z['long']} / 8",
            f"{z['exact']} / 16",
            f"{z['restricted']} / 16",
        ]
    )
d.table(428, [91, 101, 106, 108, 103], rows, ht=25)
d.para(
    585,
    "The two record-count columns show unrestricted results. The restricted trial selects the highest-scoring valid letter from the first logits. The original task allows up to eight tokens before grading. Neither procedure reads the answer key during generation.",
    bottom=644,
)
pair(
    685,
    "Practical choice",
    "For this narrow task the 1.7B model is a useful first step. It returned 13 exact labels with W12 and 15 with a restricted answer.",
    "What sixteen cases cannot show",
    "The 8B test changed size and precision together. A perfect score on this set does not establish general retrieval accuracy.",
)

top(
    8,
    "Numerical answers",
    "When matching tokens is not enough",
    "The small model often began with an explanation. It returned no exact integer-only answer within the original 48-token limit across 60 coding and 80 math tasks.",
    "Separate follow-ups    /    integer_probe.py, transfer.py, instruction.py",
)
d.sub(209, "A format constraint can create a new error")
d.para(
    242,
    "Requiring digits or an end marker after the first digit solved 4 of 140 cases on 0.6B. It also turned a plausible first answer of 20 into 20000. A second rule forces just the first digit and ends at the next non-digit or after five digits.",
    bottom=298,
)
rows = [["Model", "Original 140", "New 80, digits only", "New 80, early stop"]]
for k, z in s["transfer"].items():
    rows.append([k, str(z["original"]), str(z["grammar"]), str(z["stop"])])
d.table(310, [88, 113, 155, 153], rows, ht=26)
d.para(
    444,
    "Counts are exact integers. The original column applies the early stop rule to the 140 previously scored questions. The two right columns use the same 80 new questions with different numbers in the same template families.",
    s=10.6,
    lead=14.5,
    bottom=489,
)
d.sub(521, "Can examples teach the answer format?")
rows = [["Model", "Plain prompt", "Three examples", "Improvement"]]
for k, z in s["instruction"].items():
    rows.append(
        [k, f"{z['plain']} / 80", f"{z['examples']} / 80", f"+{z['examples'] - z['plain']}"]
    )
d.table(543, [98, 123, 152, 136], rows, ht=24, emph=(3,))
d.para(
    672,
    "A third, distinct set of 80 variants uses unconstrained greedy decoding with a 16-token limit. Adding a system instruction and three demonstrations together helped the larger models. This design cannot separate the effects of those two changes.",
    s=10.8,
    lead=14.5,
    bottom=724,
)
d.para(
    748,
    "All 400 main and follow-up prompts are distinct. Shared templates limit generalization. Open-ended prompts have no correctness score.",
    s=10.4,
    lead=14,
    bottom=775,
)

top(
    9,
    "Energy and limits",
    "Fewer joules can mean higher power",
    "Three measurement windows per method used the separate twelve-passage control. Each window contained 384 output tokens. The counter covers the GPU only.",
    "NVML cumulative energy counter    /    results/live.json, energy windows",
)
energy = s["energy"]
stamp(206, "GPU joules per output token", "Lower is better")
bars(
    248,
    [(label, energy[m]["jpt"], m == "v1") for label, m in zip(labels, methods)],
    0.53,
    125,
    34,
    ".4f",
)
rows = [["Method", "Lowest J/token", "Highest J/token", "Median power"]]
for label, m in zip(labels, methods):
    z = energy[m]
    rows.append([label, f"{z['minimum']:.4f}", f"{z['maximum']:.4f}", f"{z['power']:.1f} W"])
d.table(364, [127, 127, 130, 125], rows, ht=27, emph=(2,))
d.para(
    500,
    "The v1 rule reduced median energy per token by "
    + pct(1 - energy["v1"]["jpt"] / energy["scalar"]["jpt"])
    + " against the scalar control. The GPU drew more power while active. Finishing earlier more than offset the increase on these passages.",
    bottom=560,
)
d.sub(592, "Where the measurement ends")
d.para(
    623,
    "The host, memory outside the GPU, power supply and cooling are excluded. Background GPU activity enters the energy reading. We rotated the method order and did not subtract idle power. These are separate samples from the 240 chat timings.",
    bottom=683,
)
d.para(
    717,
    "There is no rack measurement or procurement quote. The 50,000 tokens/s, 120 kW and 30% cost targets remain unverified. No matched MLPerf 405B, Blackwell or Vera Rubin result was produced.",
    s=10.8,
    lead=14.4,
    bottom=772,
)

top(
    10,
    "Reproduction",
    "What can be verified independently",
    "The source bundle includes raw timings, model output IDs, a local dashboard and offline tests. Model weights and proprietary runtimes are obtained separately.",
    "Ardoise X288    /    Software v2.0.0    /    Independent research",
)
d.sub(209, "01   Verify the downloaded evidence")
d.text(L, 251, "python -B -S audit.py --manifest", 10.3, "c", M)
d.text(L, 273, "python -B -S -m unittest -v test_serve test_evidence test_probes", 10.3, "c", M)
d.para(
    304,
    "Run in the unmodified release directory. The audit checks membership, file hashes, timing arithmetic, width decisions, output agreement and answer keys. It does not rerun CUDA. See REPRODUCE.md for all four checkpoints and the two independent runtimes.",
    bottom=361,
)
d.sub(394, "02   Inspect the demo or run the API")
d.para(
    427,
    "Open dashboard.html offline to compare the recorded results. The optional local server accepts greedy chat requests with a single active model. It implements model listing and non-streaming chat completions. See docs/API.md for limits and examples.",
    bottom=485,
)
d.para(
    513,
    "Twelve real HTTP calls exercised the 0.6B, 1.7B and 4B profiles. The 8B W4 route needs a longer calibration prefix and remains outside the chat service. No prompt is forwarded to a hosted model.",
    s=10.8,
    lead=14.5,
    bottom=564,
)
d.sub(593, "03   Inspect the sources and hardware boundary")
for i, (title, url) in enumerate(
    [
        ("X288 v2.0.0 release", "https://github.com/LuxuriantTech/X288/releases/tag/v2.0.0"),
        ("Original v1 measurements", "https://github.com/LuxuriantTech/X288/tree/v1.0.0/results"),
        ("Qwen3 model family", "https://huggingface.co/Qwen/Qwen3-1.7B"),
        ("llama.cpp b13368", "https://github.com/ggml-org/llama.cpp/releases/tag/b13368"),
        ("ExLlamaV3 v1.7.6", "https://github.com/turboderp-org/exllamav3/releases/tag/v1.7.6"),
        (
            "NVIDIA NVML device energy API",
            "https://docs.nvidia.com/deploy/nvml-api/group__nvmlDeviceQueries.html",
        ),
    ]
):
    d.link(L + 254 * (i % 2), 628 + (i // 2) * 25, title, url, 10.2, 236)
d.note(
    715,
    "Hardware stays experimental",
    "The retained RTL describes earlier simulated logic. The P06 KiCad board lacks physical qualification. Do not manufacture, connect or energize the board.",
)
if not d.endpage():
    raise SystemExit("Layout validation failed")
