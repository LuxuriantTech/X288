"""Create the monochrome v2.2 engineering report from the release evidence."""

import json
from book import Page, E, R, L, RGT, M

s = json.loads((E / "summary-2.2.json").read_bytes())
primary = s["perf"]["0.6B"]
run = primary["methods"]
cmp = primary["comparisons"]
full = run["vector"]
base = run["v1"]
main = cmp["vector_vs_v1"]
math = s["math"]
repo = "https://github.com/LuxuriantTech/X288"
tree = repo + "/blob/v2.2.0/"
names = {
    "v1": "v1",
    "adaptive": "v2.1",
    "width": "Width rule only",
    "prior": "Width and prior",
    "vector": "v2.2 full",
}
d = Page(
    R / "X288-v2.2.0-EN.pdf",
    "X288 v2.2.0 | Energy per token and verified decoding",
    8,
    "ENGINEERING REPORT",
)


def pct(item):
    return f"{item:+.2f}%".replace("-", "−")


def rate(x):
    return f"{x:.2f}"


def energy(x):
    return f"{x:.4f}"


def tag(y, t):
    d.text(L, y, t.upper(), 9.2, "c", M)


def rule(y):
    d.line(L, y, RGT, lw=0.6)


def metric(x, y, w, big, label):
    d.text(x, y, big, 24.5, "h", w)
    d.text(x, y + 21, label, 9.3, "m", w)


def stamp(x, y, text, w):
    d.box(x, y, w, 24, 0, 0)
    d.mid(x + w / 2, y + 15, text, 9.2, "c", w - 8, True)


# 01
d.top(
    "01    /    Findings                                     30 December 2026",
    "X288   /   Energy per token",
    "A learned fallback and aligned CUDA loads increased decode throughput and reduced GPU energy per output token on the same set of requests.",
    "Ardoise X288   /   Qwen3 inference on one NVIDIA GeForce RTX 4070 Ti",
    28,
)
d.line(L, 195, RGT, lw=1.4)
metric(L, 233, 152, pct(main["speed_pct"]), "Decode rate vs v1   ·   0.6B")
metric(220, 233, 155, pct(main["energy_pct"]), "GPU J/token vs v1   ·   0.6B")
metric(402, 233, 150, f"{math[2]['assisted']} / 64", "Math answers   ·   4B")
rule(275)
d.note(
    307,
    "The same 128 requests in five different orders",
    f"The full path delivered {rate(full['tps'])} decode tokens/s against {rate(base['tps'])} for the v1 controller. Average board energy fell from {energy(base['jpt'])} to {energy(full['jpt'])} joules per output token. All 3,200 timed replies on this workload matched scalar W12, including the stop boundary.",
    bottom=386,
)
d.note(
    408,
    "Where the gain came from",
    "Changing the block width alone left the number of GPU dispatches unchanged. When a token had no earlier occurrence, the new controller proposed a continuation from 128 learned transitions. This reduced dispatches from 4,687 to 4,126 per pass.",
    bottom=490,
)
d.note(
    515,
    "A separate test of calculator assistance",
    "On 64 new arithmetic questions, Qwen3-4B improved from 46 to 52 exact answers. The test compares two assisted routes on identical questions. It includes rejected replies in the denominator. The 1.7B model improved most, from 24 to 38.",
    bottom=595,
)
rule(619)
d.text(L, 645, "Reading guide", 14, "b")
for i, (a, b) in enumerate(
    [
        ("02   Proposal and verification", "05   Transfer across model sizes"),
        ("03   Controlled comparisons", "06   Arithmetic accuracy"),
        ("04   Board energy and timing", "07   Error analysis  /  08   Audit"),
    ]
):
    d.text(L, 672 + 22 * i, a, 10.6, "m", 245)
    d.text(311, 672 + 22 * i, b, 10.6, "m", 240)
d.link(L, 760, "Open the release and recorded evidence", repo + "/releases/tag/v2.2.0")

# 02
d.top(
    "02    /    Architecture",
    "When the history has no match",
    "The current token selects a draft. The W12 model checks that draft and always supplies the correction. The table cannot directly emit an answer.",
    "Source   /   width22.py, verify22.cu, reuse.cu and recorded request C22-16",
    25,
)
tag(200, "One decoding step   /   single CUDA stream")
d.node(L, 222, 140, 48, "Committed IDs", "Visible history")
d.node(224, 222, 147, 48, "Suffix search", "Longest match, up to 24")
d.node(412, 222, 140, 48, "Width rule", "1, 2, 4 or 8 lanes")
d.arrow(183, 246, 224, 246)
d.arrow(412, 246, 371, 246)
d.line(297, 270, 297, 290, lw=1.05)
d.line(154, 290, 442, 290, lw=1.05)
d.arrow(154, 290, 154, 320)
d.arrow(442, 290, 442, 320)
d.text(162, 306, "Prior match", 9.3, "m")
d.end(434, 306, "No match", 9.3, "m")
d.node(L, 320, 221, 51, "Copy the continuation", "Nearest tie, then periodic copy")
d.node(331, 320, 221, 51, "Look up a continuation", "128 transitions and a default", True)
d.line(154, 371, 154, 390, lw=1.05)
d.line(442, 371, 442, 390, lw=1.05)
d.line(154, 390, 442, 390, lw=1.05)
d.arrow(298, 390, 298, 410)
d.node(196, 410, 204, 49, "W12 verifier", "Causal predictions")
d.arrow(400, 434, 427, 434)
d.node(427, 410, 125, 49, "Commit", "First error or end")
d.text(L, 428, "Scalar tail", 10.3, "b")
d.text(L, 444, "Skip the draft", 9.2, "r")
d.arrow(126, 434, 196, 434)
d.sub(501, "A real correction on the first block")
d.para(
    534,
    "Request C22-16 asks how to read a text file in Java. Prefill emits “Here” (ID 8420). There is no earlier match. The table supplies three candidates for a block of four.",
    s=10.9,
    lead=15.3,
)
d.table(
    576,
    [121, 111, 113, 164],
    [
        ["Position", "Proposal", "Verified ID", "Action"],
        ["1", "594", "594", "Accept"],
        ["2", "264", "264", "Accept"],
        ["3", "22756", "4285", "Correct and stop"],
    ],
    formats="lmml",
    ht=24,
    emph=(3,),
)
d.para(
    700,
    "The draft suggests “Here’s a rectangle”. The verifier returns “Here’s a simple” and ends the block. Two correct guesses and one correction advance three tokens in one dispatch. No later guesses survive this block.",
    s=10.75,
    lead=15,
)
d.text(L, 766, "The next step sees only the corrected history.", 10.2, "b", M)

# 03
d.top(
    "03    /    Isolation tests",
    "Which change mattered?",
    "Five methods use the same pinned transfer, cache representation and W12 weights. Each row changes the decision rule, the draft or the projection code.",
    "Source   /   results/traffic22-0.6B.json   /   128 requests per method and round",
)
rows = [["Method", "Dispatches", "Tokens/s", "J/token", "Wall tokens/s"]]
for k, v in run.items():
    rows.append(
        [names[k], f"{v['dispatches']:,}", rate(v["tps"]), energy(v["jpt"]), rate(v["wall_tps"])]
    )
d.table(197, [138, 95, 86, 80, 110], rows, ht=25, emph=(5,))
d.para(
    372,
    "Decode tokens/s excludes the first prediction. Wall tokens/s covers the full window, including prompt processing. Dispatches count calls after the first token in one pass. Each pass produced 5,877 output IDs.",
    s=10.7,
    lead=14.9,
)
d.sub(448, "Step-by-step comparisons")
rows = [["Change", "Speed", "Energy", "95% speed interval"]]
for label, k in [
    ("Width rule over v1", "width_vs_v1"),
    ("Add fallback", "prior_vs_width"),
    ("Align weight reads", "vector_vs_prior"),
    ("Full path over v1", "vector_vs_v1"),
    ("Full path over v2.1", "vector_vs_adaptive"),
]:
    v = cmp[k]
    rows.append(
        [label, pct(v["speed_pct"]), pct(v["energy_pct"]), " to ".join(map(pct, v["ci95"]))]
    )
d.table(469, [160, 86, 85, 178], rows, ht=24, emph=(4,))
d.para(
    639,
    "Each percentage compares two measured configurations. Successive percentages compound. The intervals resample complete prompts in pairs and describe speed variation across these prompts on this GPU.",
    s=10.8,
    lead=15.3,
)
d.note(
    712,
    "The learned fallback did most of the work",
    "There were 2,495 fallback calls per pass. They advanced 604 tokens beyond the first guaranteed token of each call. Later block boundaries changed as well, so the net saving was 561 dispatches.",
)


# 04
d.top(
    "04    /    Energy",
    "Joules for the same work",
    "Each window includes prompt processing and 5,877 output tokens. The counter measures GPU board energy. Lower values are better.",
    "Source   /   NVML cumulative energy counter   /   Qwen3-0.6B, batch one",
)
tag(201, "Joules per generated token   /   zero-based scale")
for i, k in enumerate(["v1", "adaptive", "width", "prior", "vector"]):
    y = 235 + 29 * i
    v = run[k]["jpt"]
    d.text(L, y, names[k], 10.6, "m", 122)
    d.box(181, y - 10, 286 * v / 0.52, 12, 0 if k == "vector" else 1, 0.85)
    d.end(RGT, y, energy(v), 10.7, "c", 68)
d.sub(396, "Paired readings in all five rounds")
rows = [["Round", "v1 J/token", "v2.2 J/token", "Energy change", "Speed change"]]
for i in range(5):
    rows.append(
        [
            i + 1,
            energy(base["jpt_by_round"][i]),
            energy(full["jpt_by_round"][i]),
            pct(main["round_energy_pct"][i]),
            pct(main["round_speed_pct"][i]),
        ]
    )
d.table(419, [69, 97, 102, 122, 119], rows, ht=24)
d.para(
    592,
    "The methods used the same shuffled prompt order within each round. Each method ran in each of the five positions once. The full path was faster and used less board energy than v1 in every round.",
    s=11,
    lead=15.3,
)
d.note(
    674,
    "Limits of the measurement",
    "NVML counts other activity on the same board. The windows exclude new graph construction, tokenization and HTTP. They do not measure CPU power, whole-system energy or cooling. A window is a single energy observation regardless of how many tokens it contains.",
)

# 05
d.top(
    "05    /    Transfer checks",
    "Model size and workload",
    "Two larger checkpoints repeat the comparison on 48 of the same prompts. The selection takes the first 16 coding, 16 conversation and 16 math questions.",
    "Source   /   results/traffic22-0.6B.json, traffic22-1.7B.json and traffic22-4B.json",
    26,
)
tag(200, "Matched v1 and full v2.2   /   decode tokens per second")
rows = [["Qwen3", "Prompts", "Rounds", "v1", "v2.2", "Change"]]
for size, item in s["perf"].items():
    arms = item["methods"]
    rows.append(
        [
            size,
            item["cases"],
            arms["vector"]["windows"],
            rate(arms["v1"]["tps"]),
            rate(arms["vector"]["tps"]),
            pct(item["comparisons"]["vector_vs_v1"]["speed_pct"]),
        ]
    )
d.table(219, [85, 82, 73, 79, 80, 110], rows, ht=25)
tag(353, "Matched v1 and full v2.2   /   board joules per output token")
rows = [["Qwen3", "v1", "v2.2", "Change", "Faster prompts"]]
for size, item in s["perf"].items():
    arms = item["methods"]
    v = item["comparisons"]["vector_vs_v1"]
    rows.append(
        [
            size,
            energy(arms["v1"]["jpt"]),
            energy(arms["vector"]["jpt"]),
            pct(v["energy_pct"]),
            f"{v['faster']} of {v['total']}",
        ]
    )
d.table(371, [86, 86, 86, 104, 147], rows, ht=25)
d.para(
    497,
    "Faster prompts count cases with lower mean decode time. The larger-model runs reverse the method order once. They provide only two energy observations per method. None of these tests changes the GPU.",
    s=10.6,
    lead=14.9,
)
d.sub(566, "A smaller effect on older passages")
old = primary["historical"]["methods"]
d.para(
    600,
    f"The historical set uses twelve 256-token prefixes repeated eight times per window. On 0.6B the new path rose from {rate(old['v1']['tps'])} to {rate(old['vector']['tps'])} tokens/s, a 3.75% gain. GPU energy per token fell 6.33%. The earlier passages were already available during development.",
    s=10.9,
    lead=15.35,
)
d.note(
    697,
    "Why the gap matters",
    "The fallback only operates on previously unseen tokens in the current request. More repetition leaves fewer such opportunities. Dispatches fell from 1,912 to 1,872 on the older workload, a much smaller reduction than on the fresh questions.",
)

# 06
d.top(
    "06    /    Calculator assistance",
    "More correct integer answers",
    "Each model generated one reply per format on 64 new problems. The v2.1 decoder stayed fixed during scoring. A separate run checked the full v2.2 path.",
    "Source   /   results/arith22-*.json and results/vector22-*.json   /   48-ID limit",
    26,
)
rows = [["Qwen3", "v2.1", "Parser only", "v2.2", "Gained", "Lost", "Rejected"]]
for row in math:
    rows.append(
        [
            row[k]
            for k in ("model", "previous", "parser_only", "assisted", "gained", "lost", "invalid")
        ]
    )
d.table(196, [74, 56, 89, 61, 72, 65, 92], rows, ht=26, emph=(3,))
d.para(
    325,
    "Parser only applies the new parser to old replies. Gained and lost compare the two complete assisted formats. Rejected replies count as errors. Each score uses the same denominator of 64.",
    s=10.8,
    lead=15,
)
d.sub(394, "Where the improvement came from")
d.para(
    426,
    "The revised prompt demonstrates six calculations, including elapsed time, percentage discounts and inverse problems. The parser accepts bounded decimal literals and checked equalities. Exact fractions avoid rounding during evaluation.",
    s=11,
    lead=15.3,
)
d.para(
    493,
    "On 4B, the new parser alone raised the score from 46 to 48. With the new prompt, 52 matched. The remaining twelve included eight rejected expressions and four valid calculations with the wrong answer.",
    s=11,
    lead=15.3,
)
tag(572, "Generation time for 64 requests   /   seconds")
rows = [["Qwen3", "v2.1", "v2.2", "Time change", "v2.2 ID matches"]]
for row in math:
    t = row["totals"]
    a, b = t["previous"]["wall_us"], t["assisted"]["wall_us"]
    rows.append(
        [
            row["model"],
            rate(a / 1e6),
            rate(b / 1e6),
            pct(100 * (b / a - 1)),
            f"{row['vector_matches']} of 64",
        ]
    )
d.table(589, [82, 78, 78, 113, 158], rows, ht=24)
d.para(
    711,
    "Times include prompt evaluation and generation, excluding tokenization, graph construction and the calculator. All 192 new assisted replies retained every output ID when rerun with the full v2.2 controller and aligned projections.",
    s=10.8,
    lead=15,
)

# 07
d.top(
    "07    /    Error analysis",
    "How to read a model reply",
    "Three Qwen3-4B records illustrate the difference between selecting an expression, evaluating it and interpreting a question.",
    "Source   /   holdout22.py and results/arith22-4B.json   /   Questions abridged",
    26,
)
examples = [
    (
        "M22-18",
        "Elapsed time",
        "A swimming lesson begins at 10:50 and lasts 40 minutes. How many minutes past eleven does it end?",
        "(10*60+50+40)-11*60",
        "30",
        "30",
        "The new reply uses a single time unit. The old reply mixed a time of day with words and could not be evaluated.",
    ),
    (
        "M22-08",
        "An extra subtraction",
        "Two towers are 41 and 11 blocks tall. How many blocks must move from the taller tower to the shorter one to make them equal?",
        "(41-11)/2 - 11",
        "4",
        "15",
        "Moving a block decreases the gap by two. Half the difference was already correct. The new reply subtracts eleven again and loses a point the old reply earned.",
    ),
    (
        "M22-35",
        "A rejected function",
        "A machine makes complete 12 metre coils from 67 metres of wire. How many metres of wire remain?",
        "67 - (12*floor(67/12))",
        "Rejected",
        "7",
        "The model selected a useful calculation. The grammar excludes function calls, so the evaluator rejected it. The original expression, 67 − 12 × 5, succeeded.",
    ),
]
for i, (key, title, q, expr, result, target, note) in enumerate(examples):
    y = 197 + 175 * i
    rule(y)
    d.text(L, y + 24, key, 9.3, "c", 65)
    d.text(118, y + 24, title, 13.4, "b", 429)
    d.para(y + 48, q, s=10.8, lead=14.7, bottom=y + 65)
    d.box(L, y + 78, M, 31, 0, 0)
    d.text(L + 10, y + 98, expr, 10.6, "c", 208, white=True)
    d.text(275, y + 98, "Result  " + result, 10.3, "c", 132, white=True)
    d.text(439, y + 98, "Key  " + target, 10.3, "c", 100, white=True)
    d.para(y + 130, note, s=10.55, lead=14.4, bottom=y + 161)
rule(722)
d.para(
    746,
    "The calculator never executes generated code. An exact integer match measures the returned number and can still conceal a faulty interpretation.",
    s=10.45,
    lead=14.4,
    f="m",
)


# 08
d.top(
    "08    /    Evidence and limits",
    "Reproducing the result",
    "The release contains measurement records with checksums and code to reconstruct the reported comparisons. Model weights and proprietary runtimes are supplied separately.",
    "Source   /   LuxuriantTech/X288   /   v2.2.0   /   Original software and RTL under Apache 2.0",
    26,
)
tag(201, f"Windows x64   /   {s['device']}   /   driver {s['driver']}")
d.para(
    231,
    "The transition table was fitted on public v2.0 responses. The v2.1 traces guided development. Fresh prompts were frozen before measurement. Future tuning requires a new test set for claims about unseen requests.",
    s=11,
    lead=15.4,
)
for i, (title, txt, link, url) in enumerate(
    [
        (
            "01    Recalculate the measurements",
            "Run python -B -S audit.py --manifest from a clean release tree. This verifies file checksums and replays the saved decisions, corrections, stop markers, order, energy counters and math scores. No GPU is required.",
            "Open the verification guide",
            tree + "REPRODUCE.md",
        ),
        (
            "02    Check the execution path",
            "Run tokens22.py with the pinned tokenizer. The script re-encodes input IDs, decodes the arithmetic replies and verifies the expanded transition table. CUDA tests also compare the first logit row for three block widths on one historical prompt.",
            "Inspect the learned draft",
            tree + "docs/WIDTH22.md",
        ),
        (
            "03    Repeat the experiment",
            "Rerun the models sequentially on an idle device in a separate copy. For the reported speed interval, 2,000 bootstrap draws resample whole prompts. Those intervals cannot establish variation across devices or days.",
            "Review the measurement protocol",
            tree + "docs/EXPERIMENT22.md",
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
    "X288 is experimental CUDA inference software. Separate RTL and KiCad studies have no manufacturing qualification. These measurements do not establish a physical X288 processor, an MLPerf 405B result, an advantage over Blackwell or Vera Rubin, or a rack power or cost target.",
    s=10.8,
    lead=15.5,
)
if not d.endpage():
    raise SystemExit("Layout verification failed")
