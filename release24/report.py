"""Build the X288 v2.4.0 English report from an audited release summary.

python -B release24/report.py             # requires release24/results/summary.json
python -B release24/report.py --pending   # protocol only, separate file
"""

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "docs"))
from book import Page, L, RGT, M

TITLE = "X288 v2.4.0 | Long prompts and full training"
REPORT = HERE / "X288-v2.4.0-EN.pdf"
PROTOCOL = HERE / "X288-v2.4.0-Protocol-EN.pdf"
LENGTHS = ("128", "512", "1024", "2048")
ENDS = ("128", "2048")
ARMS = ("nova", "v24")


def pct(v):
    return "0.00%" if abs(v) < 0.005 else f"{v:+.2f}%"


def ci(pair):
    return f"{pair[0]:+.1f} to {pair[1]:+.1f}"


def effect(v):
    if abs(v) < 0.005:
        return "was nearly unchanged"
    return f"{'rose' if v > 0 else 'fell'} by {abs(v):.2f}%"


def by_arm(row, metric, places=2):
    return [f"{row['methods'][arm][metric]:,.{places}f}" for arm in ARMS]


def label(k):
    return f"{int(k):,}"


class Report(Page):
    def begin(self, tag, title, source, intro=None):
        if self.p:
            self.c.showPage()
        self.p += 1
        self.bounds = []
        dest = f"page{self.p}"
        self.c.bookmarkPage(dest)
        self.c.addOutlineEntry(title, dest)
        for k in range(3):
            self.line(L + 1 + 4 * k, 42, L + 7 + 4 * k, 29, 1.9)
        self.text(L + 23, 39, "ARDOISE   /   X288", 10, "h")
        self.end(RGT, 39, self.cat + "     /     v2.4.0", 8.6, "c")
        self.line(L, 52, RGT, lw=1.15)
        self.text(L, 79, f"{self.p:02d}   /   {tag.upper()}", 9.2, "c", M)
        if intro:
            self.text(L, 119, title, 26.5, "h", M)
            self.para(147, intro, s=12, lead=16, f="m", bottom=181)
        self.line(L, 791, RGT, lw=0.85)
        self.text(L, 809, source, 8.35, "m", 421)
        self.end(RGT, 809, f"{self.p:02d}   /   {self.n:02d}", 8.6, "c")

    def strip(self, top, values):
        cell = M / len(values)
        self.box(L, top, M, 73, 0, 0)
        for i, (n, name) in enumerate(values):
            x = L + cell * i + 12
            self.text(x, top + 35, n, 22.5, "b", cell - 15, white=True)
            self.text(x, top + 56, name, 8.3, "c", cell - 15, white=True)

    def paired_bars(self, top, rows):
        # Both sets start at zero and use a common scale in milliseconds.
        ceiling = max(row["methods"][arm]["ttft_ms"] for row in rows for arm in ARMS)
        self.text(L, top, "Mean time to first token, ms", 13, "b")
        for j, (name, shade) in enumerate([("v2.3", 0.55), ("v2.4", 0)]):
            x = RGT - 114 + j * 63
            self.box(x, top - 7, 17, 7, shade, 0)
            self.text(x + 22, top, name, 9.8, "m")
        self.line(L, top + 10, RGT)
        x = L + 86
        for i, (k, row) in enumerate(zip(LENGTHS, rows)):
            y = top + 33 + i * 40
            self.end(x - 12, y + 4, label(k), 10, "c")
            for j, arm in enumerate(ARMS):
                v = row["methods"][arm]["ttft_ms"]
                dx = v / ceiling * 291
                self.box(x, y - 10 + 12 * j, dx, 8, 0.55 if not j else 0, 0)
                self.text(x + dx + 6, y - 3 + 12 * j, f"{v:,.1f}", 8.5, "c", 53)
            self.end(RGT, y + 4, pct(row["delta"]["ttft_pct"]), 10, "c", 64)
        self.line(x, top + 16, x, top + 169, 0.6)
        self.line(L, top + 177, RGT)
        self.text(
            L,
            top + 195,
            "Rows show input tokens. Shorter bars mean less time waiting for the first output token.",
            9.6,
            "r",
            M,
        )


def cover(d, a, t, reuse=None):
    rows = [a["lengths"][k] for k in LENGTHS]
    last = rows[-1]["delta"]
    d.begin(
        "Qwen3-8B inference   /   Full training on a separate byte model",
        TITLE,
        "Release evidence   /   release24/results/summary.json     •     GPU software measurements",
    )
    d.text(L, 132, "Long prompts and", 42, "h", M)
    d.text(L, 177, "full training", 42, "h", M)
    d.para(
        214,
        f"At 2,048 input tokens, the first-token wait {effect(last['ttft_pct'])} with v2.4 versus v2.3 (95% interval {ci(last['ttft_ci95'])}%). Throughput over the full request stream {effect(last['e2e_pct'])}.",
        s=13,
        lead=17.4,
        f="m",
        bottom=272,
    )
    d.paired_bars(307, rows)
    d.sub(547, "What changed for a complete training run?")
    d.para(
        576,
        f"On a separate {t['parameters']:,}-parameter model, median run time went from {t['baseline_seconds']:.2f} to {t['optimized_seconds']:.2f} seconds. The median paired speed ratio was {t['speedup']:.3f}×. Timing included initialization, validation and checkpoint reload. The held-out loss check {'passed' if t['quality_pass'] else 'failed'}.",
        bottom=633,
    )
    d.note(
        665,
        "Where document reuse helped" if reuse else "Measurement scope",
        (
            f"On the same RTX 4070 Ti, four questions per file gave a 75% cache hit rate. With a 648 MiB private buffer, first-token time {effect(reuse['delta']['ttft_pct'])} and stream throughput {effect(reuse['delta']['e2e_pct'])}. These figures include the first read. Independent requests have no such reuse."
            if reuse
            else "These measurements apply to CUDA software on one RTX 4070 Ti. Performance on a proposed accelerator remains unknown."
        ),
        bottom=768,
    )


def prefill(d, a):
    rows = a["lengths"]
    d.begin(
        "Inference   /   Input processing",
        "How long until the first token?",
        "Main cohort   /   lengths → methods.ttft_ms and delta.ttft_ci95     •     Lower is better",
        "Every request starts with an empty attention history. The model and execution graphs are already in memory. The timer stops when the first generated token is available to the host.",
    )
    d.sub(210, "Mean first-token latency in milliseconds")
    d.table(
        233,
        [62, 70, 70, 76, 148, 83],
        [["Input IDs", "v2.3", "v2.4", "Change", "95% interval (%)", "Wins / 16"]]
        + [
            [
                label(k),
                *by_arm(rows[k], "ttft_ms", 1),
                pct(rows[k]["delta"]["ttft_pct"]),
                ci(rows[k]["delta"]["ttft_ci95"]),
                rows[k]["delta"]["ttft_wins"],
            ]
            for k in LENGTHS
        ],
        ht=26,
        emph=(4,),
    )
    end = rows["2048"]["delta"]
    d.para(
        388,
        f"Each win is a task with lower total first-token time across four rounds. From 128 to 2,048 tokens, the relative change shifted by {end['ttft_vs128_pp']:+.2f} percentage points. The paired 95% interval for that shift was {ci(end['ttft_vs128_ci95_pp'])} points.",
        s=10.7,
        lead=14.5,
        bottom=430,
    )
    d.sub(462, "How much did the rounds vary?")
    d.table(
        486,
        [66, 79, 79, 79, 79, 127],
        [["Input IDs", "Round 1", "Round 2", "Round 3", "Round 4", "Drop best three"]]
        + [
            [
                label(k),
                *[pct(r["delta"]["ttft_pct"]) for r in rows[k]["rounds"]],
                pct(rows[k]["delta"]["ttft_drop3_pct"]),
            ]
            for k in LENGTHS
        ],
        ht=24,
    )
    d.para(
        630,
        "The last column removes the three tasks with the largest savings. At 2,048 tokens this reverses the sign. The paired interval includes zero. A general speedup at this length is unproven.",
        s=10.6,
        lead=14.4,
        bottom=670,
    )
    d.note(
        704,
        "How to read the intervals",
        "We resampled the 16 task families 10,000 times, preserving lengths, methods and rounds within each family. The middle 95% describes sensitivity to the task mix. The intervals cannot account for changes in GPU load or clock speed.",
        bottom=779,
    )


def stream(d, a):
    rows = a["lengths"]
    d.begin(
        "Inference   /   Generation and request time",
        "How fast was the full response?",
        "Main cohort   /   methods.decode_tps, e2e_tps, mean_wall_ms and p95_wall_ms",
        "The first token comes from processing the input. Decoding produces the rest. The full stream includes both stages and the gaps between sequential requests.",
    )
    d.sub(213, "Generated token IDs per second")
    d.table(
        238,
        [61, 76, 76, 69, 78, 78, 71],
        [
            [
                "Input IDs",
                "v2.3 decode",
                "v2.4 decode",
                "Change",
                "v2.3 stream",
                "v2.4 stream",
                "Change",
            ]
        ]
        + [
            [
                label(k),
                *by_arm(rows[k], "decode_tps"),
                pct(rows[k]["delta"]["decode_pct"]),
                *by_arm(rows[k], "e2e_tps"),
                pct(rows[k]["delta"]["e2e_pct"]),
            ]
            for k in LENGTHS
        ],
        ht=26,
        emph=(4,),
    )
    d.para(
        392,
        "The decoder is unchanged. Read variation in the decode column as a check on timing variability. A change in the first-token wait matters most when that wait accounts for a large fraction of total request time.",
        s=10.7,
        lead=14.5,
        bottom=430,
    )
    d.sub(462, "Time per request in milliseconds")
    d.table(
        486,
        [66, 81, 81, 81, 81, 119],
        [["Input IDs", "v2.3 mean", "v2.4 mean", "v2.3 p95", "v2.4 p95", "v2.4 first-token share"]]
        + [
            [
                label(k),
                *by_arm(rows[k], "mean_wall_ms", 1),
                *by_arm(rows[k], "p95_wall_ms", 1),
                f"{100 * rows[k]['methods']['v24']['ttft_ms'] / rows[k]['methods']['v24']['mean_wall_ms']:.1f}%",
            ]
            for k in LENGTHS
        ],
        ht=24,
    )
    d.para(
        630,
        "The 95th percentile (p95) describes the slower end of 64 requests per version at each length. The final column divides mean first-token time by mean request time.",
        s=10.6,
        lead=14.4,
        bottom=673,
    )
    last = rows["2048"]["delta"]
    d.note(
        697,
        "A separate measure excludes time between requests",
        f"At 2,048 input tokens, the rate based on summed request times changed by {pct(last['request_pct'])} (95% interval {ci(last['request_ci95'])}%). The full-stream rate uses a window timer. No task-level interval applies to that window.",
        bottom=777,
    )


def energy(d, a, code):
    rows, extra = a["lengths"], code["lengths"]
    d.begin(
        "Inference   /   Board energy and code review",
        "How much energy did requests use?",
        "Main and source cohorts   /   methods.j_per_id and rounds     •     Whole GPU board measured via NVML",
        "Each window includes prompt processing and generation. We divided the total change in the GPU energy counter by all output tokens, including stop markers. Lower joules per token means less energy for identical replies.",
    )
    d.sub(215, "Board joules per output token on the 16 main tasks")
    d.table(
        240,
        [62, 77, 77, 78, 139, 76],
        [["Input IDs", "v2.3 J/ID", "v2.4 J/ID", "Change", "Round range (%)", "Stops / 16"]]
        + [
            [
                label(k),
                *by_arm(rows[k], "j_per_id", 3),
                pct(rows[k]["delta"]["energy_pct"]),
                ci([fn(r["delta"]["energy_pct"] for r in rows[k]["rounds"]) for fn in (min, max)]),
                rows[k]["eos"],
            ]
            for k in LENGTHS
        ],
        ht=26,
        emph=(4,),
    )
    d.para(
        393,
        "The range spans four observed pairs of windows. Each counter reading covers every workload on the board. It excludes the rest of the computer. These data cannot identify energy use for a single task or isolate one software component.",
        s=10.6,
        lead=14.6,
        bottom=435,
    )
    d.sub(470, "Cross-check on eight source files")
    d.table(
        494,
        [62, 89, 85, 91, 87, 95],
        [["Input IDs", "First token", "Decode", "Full stream", "J/ID", "Stops / 8"]]
        + [
            [
                label(k),
                *[pct(extra[k]["delta"][m + "_pct"]) for m in ("ttft", "decode", "e2e", "energy")],
                extra[k]["eos"],
            ]
            for k in ENDS
        ],
        ht=26,
    )
    d.para(
        599,
        "Each change compares v2.4 with v2.3. Shorter first-token times and lower joules per ID help. Higher decode and full-stream rates help. Two rounds reverse the length and method order.",
        s=10.7,
        lead=14.5,
        bottom=646,
    )
    d.note(
        682,
        "What the code check tests",
        "The same review question precedes a short or long excerpt from the start of each of five Python and three CUDA files. Longer excerpts may reveal different evidence. Matching the reference output verifies token identity. The review suggestions were never graded for correctness.",
        bottom=774,
    )


def long_reviews(d, group):
    rows = [group["lengths"][str(n)] for n in (4096, 8192)]
    if (group["capacity"], group["requests"], group["scalar_requests"]) != (8464, 48, 12):
        raise ValueError("Unexpected multi-file design")
    d.begin(
        "Independent extension   /   Multi-file code reviews",
        "Beyond 2,048 tokens",
        "Direct engine measurements   /   release24/results/long.json     •     Six task families",
        "Six questions follow source bundles of two different lengths. Both versions use a larger allocation. This test runs the engine directly, beyond the local chat service limit.",
    )
    d.strip(
        202,
        [
            (f"{group['requests']}", "TIMED RESPONSES"),
            (f"{group['matched_ids']:,}", "MATCHED OUTPUT IDS"),
            (f"{group['cache_bytes'] / 2**20:,.0f} MiB", "RESTORED WEIGHTS"),
        ],
    )
    d.sub(310, "Time to the first token")
    d.table(
        328,
        [79, 87, 87, 84, 172],
        [["Tokens", "v2.3, ms", "v2.4, ms", "Change", "95% interval, %"]]
        + [
            [
                label(k),
                *by_arm(row, "ttft_ms", 1),
                pct(row["delta"]["ttft_pct"]),
                ci(row["delta"]["ttft_ci95"]),
            ]
            for k, row in zip(("4096", "8192"), rows)
        ],
        ht=25,
        emph=(2,),
    )
    d.para(
        430,
        "Each task uses the same question at both lengths. The review includes more source code at the longer length. The paired intervals resample all six families 10,000 times. They cannot capture GPU clock drift.",
        s=10.6,
        lead=14.5,
        bottom=481,
    )
    d.sub(506, "Full-stream throughput and board energy")
    d.table(
        524,
        [82, 95, 95, 75, 78, 84],
        [["Tokens", "v2.3, IDs/s", "v2.4, IDs/s", "Rate", "Decode", "J/ID"]]
        + [
            [
                label(k),
                *by_arm(row, "e2e_tps"),
                *(pct(row["delta"][field + "_pct"]) for field in ("e2e", "decode", "energy")),
            ]
            for k, row in zip(("4096", "8192"), rows)
        ],
        ht=25,
        emph=(2,),
    )
    d.para(
        626,
        "The last three columns show relative changes. Both rounds start each request from scratch. The order of lengths and the method that goes first at each length reverse in the second round.",
        s=10.6,
        lead=14.5,
        bottom=673,
    )
    end = rows[-1]
    d.note(
        701,
        "How consistent was the result at 8,192 tokens?",
        f"First-token time changed by {pct(end['rounds'][0]['delta']['ttft_pct'])} and {pct(end['rounds'][1]['delta']['ttft_pct'])} across rounds. The new path was faster on {end['delta']['ttft_wins']} of six tasks after pooling the two observations per method.",
        bottom=780,
    )


def prefix(d, p):
    if (p["requests"], p["scalar_requests"], p["misses"], p["hits"]) != (128, 32, 16, 48):
        raise ValueError("Unexpected shared-prefix design")
    d.begin(
        "Separate workload   /   Exact prefix reuse",
        "Four questions about one file",
        "Shared-document scenario   /   prefix     •     Same v2.3 decoder in both paths",
        "Four distinct review prompts share the first 1,536 input tokens of a source file. Each prompt totals 2,048 tokens. The first request builds a cache. The three that follow can reuse part of its work.",
    )
    d.strip(
        207,
        [
            (str(p["misses"]), "CACHE BUILDS"),
            (str(p["hits"]), "CACHE HITS"),
            (f"{p['cache_mib']:,.0f} MiB", "EXTRA CACHE"),
        ],
    )
    d.para(
        309,
        "Eight files run twice in matched order. Both paths use the v2.3 engine. The reuse path stores query, key and value projections across 36 layers. A hit recomputes matrix products for the final 512 rows and still runs full causal attention. It never reuses a generated answer.",
        s=10.8,
        lead=15,
        bottom=365,
    )
    data = [
        ("First token on cache build, ms", "miss", "miss_ms", 1),
        ("First token on hit, ms", "hit", "hit_ms", 1),
        ("First token overall, ms", "ttft", "ttft_ms", 1),
        ("Decode, IDs/s", "decode", "decode_tps", 2),
        ("Full stream, IDs/s", "e2e", "e2e_tps", 2),
        ("Board energy, J/ID", "energy", "j_per_id", 3),
    ]
    d.table(
        380,
        [204, 100, 103, 102],
        [["Measure", "v2.3", "With reuse", "Change"]]
        + [
            [
                name,
                *[f"{p['methods'][j][field]:,.{digits}f}" for j in ("nova", "reuse")],
                pct(p["delta"][key + "_pct"]),
            ]
            for name, key, field, digits in data
        ],
        ht=26,
        emph=(3, 5),
    )
    d.para(
        589,
        f"All {p['requests']} timed responses matched {p['scalar_requests']} scalar controls across {p['matched_ids']:,} generated IDs. The overall figures include the first request for every file. The baseline uses the same request positions to define the two subsets.",
        s=10.8,
        lead=15,
        bottom=640,
    )
    d.note(
        676,
        "This result depends on the sequence of requests",
        "Three quarters of the cache-enabled requests found an exact match. An isolated prompt has no earlier work to reuse. Different ordering, a changed prefix or tighter memory limits can alter the benefit. The main comparison starts every prompt from scratch.",
        bottom=778,
    )


def train(d, t):
    d.begin(
        "Full training   /   From scratch",
        "What did a complete run cost?",
        "Training   /   results/summary.json     •     Four paired seeds in CD, DC, DC, CD order",
        f"All {t['parameters']:,} parameters of a small byte decoder were trained from random initialization. The timer includes graph capture, {t['steps']:,} updates, validation, checkpoint writing and verified reload.",
    )
    d.strip(
        207,
        [
            (f"{t['speedup']:.3f}×", "ELAPSED RATIO  C / D"),
            (pct(t["energy_saving_pct"]), "BOARD ENERGY SAVING"),
            (f"{t['delta_nll']:+.4f}", "LOSS CHANGE, NATS/BYTE"),
        ],
    )
    d.para(
        310,
        "C replays the earlier CUDA graph one update at a time. D groups five updates per graph and uses BF16 for the training residual stream and LayerNorm inputs and affine values. Master weights and AdamW state stay in FP32. These changes can affect rounding.",
        s=10.9,
        lead=15,
        bottom=359,
    )
    fields = [
        ("Complete elapsed time, seconds", "seconds", 3),
        ("Of which graph capture, seconds", "capture_seconds", 3),
        ("Board energy per complete run, J", "j", 1),
        ("Peak allocated memory, MiB", "peak_mib", 1),
        ("Held-out loss, nats/byte", "nll", 4),
    ]
    d.table(
        376,
        [238, 134, 137],
        [["Measure", "C   /   One step", "D   /   Five steps"]]
        + [
            [name, *[f"{t[j + '_' + field]:,.{digits}f}" for j in ("baseline", "optimized")]]
            for name, field, digits in fields
        ],
        ht=25,
        emph=(1,),
    )
    d.para(
        551,
        f"D finished sooner in {t['speed_wins']} of 4 pairs. The elapsed ratios ranged from {t['speedup_min']:.3f}× to {t['speedup_max']:.3f}×. Board energy fell in {t['energy_wins']} of 4 pairs. Observed savings ranged from {pct(t['energy_saving_min_pct'])} to {pct(t['energy_saving_max_pct'])}. Columns show medians except for peak memory, which shows the maximum. Headline values are paired medians.",
        s=10.8,
        lead=15,
        bottom=615,
    )
    d.note(
        656,
        "How to read the comparison",
        "An elapsed ratio above 1 means D finished sooner. A positive energy saving means D used fewer board joules. Shared warmup falls outside the timer. Because grouping and numerical precision change together, these runs cannot separate their individual effects.",
        bottom=770,
    )


def targets(d, y, t):
    def fmt(number, suffix):
        return "n/a" if number is None else f"{number:.3f}{suffix}"

    lines = []
    for threshold in ("2.5", "2.0"):
        q = t["targets"][threshold]
        lines.append(
            [
                threshold,
                f"{q['baseline_hits']} / 4",
                f"{q['optimized_hits']} / 4",
                fmt(q["baseline_seconds"], ""),
                fmt(q["optimized_seconds"], ""),
                fmt(q["speedup"], "×"),
            ]
        )
    d.table(
        y,
        [93, 73, 73, 90, 90, 90],
        [["Nats/byte", "C hits", "D hits", "C seconds", "D seconds", "Ratio C / D"]] + lines,
        ht=26,
    )


def quality(d, t):
    d.begin(
        "Full training   /   Quality checks",
        "Did the model learn as quickly?",
        "Training   /   training_verify.py     •     Lower held-out negative log likelihood is better",
        "Finishing a fixed number of updates sooner does not guarantee reaching a useful loss sooner. Both runs use the same FP32 evaluator on documents excluded from the training set.",
    )
    d.sub(211, "First observed time at or below each loss target")
    targets(d, 234, t)
    d.para(
        338,
        f"Validation runs at initialization and every {t['interval']} updates. Times refer to the first qualifying check. We report the paired ratio only when all four seeds reach the target in both methods. An unavailable value is marked n/a. No crossing time is interpolated.",
        s=10.8,
        lead=15,
        bottom=396,
    )
    d.sub(426, "Final loss and state checks")
    verdict = "passed" if t["quality_pass"] else "failed"
    d.para(
        454,
        f"The loss check {verdict}. The largest paired change in held-out loss, D minus C, was {t['max_delta_nll']:+.4f} nats per byte. The allowed increase was 0.05. The evaluator scored {t['val_tokens']:,} held-out targets, then repeated the final evaluation on the reloaded model.",
        bottom=505,
    )
    d.table(
        525,
        [218, 91, 94, 106],
        [
            ["Exact matches across four pairs", "Weights", "Moments", "Loss traces"],
            [
                "Pairs with identical values",
                *[
                    f"{t['identical_' + field]} / 4"
                    for field in ("finals", "moments", "loss_traces")
                ],
            ],
        ],
        ht=25,
    )
    d.para(
        600,
        f"Each run used {t['steps']:,} updates of {t['batch']} sequences of {t['context']} bytes. This samples {t['tokens']:,} training targets from {t['train_bytes']:,} bytes of project documentation and code. All {t['tensors']} parameter tensors were checked for gradients and changes.",
        s=10.8,
        lead=15,
        bottom=645,
    )
    d.note(
        683,
        "What this test can establish",
        "The loss tolerance permits small numerical differences. Exact agreement is reported separately. A short run on a small, repeatedly sampled corpus cannot predict the cost of training Qwen3-8B or performance on general language tasks.",
        bottom=769,
    )


def extended(d, t, short):
    d.begin(
        "Additional training   /   Longer schedule",
        "Doubling the update budget",
        "Training extension   /   extended     •     Same four seeds with a longer schedule",
        "Each new run repeats the original 640-update sequence from scratch, then continues with 640 more deterministic batches. The same seeds make the schedules comparable and limit the independent evidence.",
    )
    d.sub(210, "Complete runs at the two budgets")
    d.table(
        234,
        [68, 79, 79, 82, 102, 99],
        [["Updates", "C seconds", "D seconds", "C / D", "Energy saving", "Loss change"]]
        + [
            [
                f"{v['steps']:,}",
                f"{v['baseline_seconds']:.3f}",
                f"{v['optimized_seconds']:.3f}",
                f"{v['speedup']:.3f}×",
                pct(v["energy_saving_pct"]),
                f"{v['delta_nll']:+.4f}",
            ]
            for v in (short, t)
        ],
        ht=27,
    )
    d.para(
        342,
        f"At {t['steps']:,} updates D finished sooner in {t['speed_wins']} of 4 pairs. Ratios ranged from {t['speedup_min']:.3f}× to {t['speedup_max']:.3f}×. The median full-run board readings were {t['baseline_j']:,.1f} J for C and {t['optimized_j']:,.1f} J for D.",
        bottom=390,
    )
    d.sub(428, "First qualifying check on the longer schedule")
    targets(d, 451, t)
    d.para(
        555,
        f"Times include initialization and every scheduled check up to the first qualifying result. Checks are {t['interval']} updates apart. The ratio is unavailable if any pair missed the target.",
        bottom=610,
    )
    d.note(
        657,
        f"The extended loss check {'passed' if t['quality_pass'] else 'failed'}",
        f"Final median losses were {t['baseline_nll']:.4f} for C and {t['optimized_nll']:.4f} for D in nats per byte. The largest paired increase was {t['max_delta_nll']:+.4f} against the same +0.05 tolerance. The extension tests whether the effect lasts longer on this workload. It offers no evidence about larger models.",
        bottom=771,
    )


def replication(d, repeat):
    old = json.loads((HERE.parent / "studies/context24/results/summary.json").read_bytes())
    d.begin(
        "Historical replication   /   Earlier software only",
        "Revisiting the earlier comparison",
        "Historical reference   /   studies/context24/results/summary.json     •     Repeat   /   replication",
        "This check compares v2.3 with the v2.2 W4 policy port. A game was detected at every original inference window. The repeat started on a quiet GPU. Both methods predate the new v2.4 path.",
    )
    d.sub(214, "Main tasks, relative change in decode throughput")
    d.table(
        237,
        [69, 92, 83, 142, 123],
        [["Input IDs", "Original", "Repeat", "Repeat 95% interval (%)", "Repeat wins / 16"]]
        + [
            [
                label(k),
                pct(old["inference"]["lengths"][k]["delta"]["decode_pct"]),
                pct(r["delta"]["decode_pct"]),
                ci(r["delta"]["decode_ci95"]),
                r["delta"]["wins"],
            ]
            for k in LENGTHS
            for r in [repeat["inference"]["lengths"][k]]
        ],
        ht=26,
    )
    d.para(
        393,
        "Both studies pair the same prompts across methods. Each row pools four rounds. The interval resamples whole task families within the repeat. It does not measure uncertainty in the difference between study dates.",
        s=10.6,
        lead=14.5,
        bottom=434,
    )
    d.sub(468, "Three ways to measure decoding at 2,048 input tokens")
    d.table(
        493,
        [201, 88, 81, 139],
        [["Cohort", "Original", "Repeat", "Repeat 95% interval (%)"]]
        + [
            [
                name,
                pct(old[key]["lengths"]["2048"]["delta"]["decode_pct"]),
                pct(r["decode_pct"]),
                ci(r["decode_ci95"]),
            ]
            for name, key in [
                ("Main tasks", "inference"),
                ("Source excerpts", "source"),
                ("Adjacent request pairs", "paired"),
            ]
            for r in [repeat[key]["lengths"]["2048"]["delta"]]
        ],
        ht=25,
    )
    d.para(
        620,
        "The last row runs each pair of methods back to back on the same request, then reverses the order in round two. It reuses the main tasks. The three rows therefore cannot be pooled as independent samples.",
        s=10.6,
        lead=14.4,
        bottom=666,
    )
    d.note(
        698,
        "What a repeat can resolve",
        "Differences between runs may reflect memory availability, clocks, temperature or competing work. Two sessions do not isolate the effect of one application. Keep these historical ratios separate from the v2.4 results.",
        bottom=774,
    )


def methods(d, a, code):
    d.begin(
        "Methods and scope",
        "What the comparison establishes",
        "Audit paths   /   release24/replay24.py and release24/training_verify.py     •     Inputs   /   studies/context24",
        "The main test keeps the model, tokenized prompts and greedy decoder fixed. One version changes how the GPU processes the prompt before generating the response.",
    )
    d.sub(212, "One resident Qwen3-8B model")
    opt = a["optimizer"]
    trim = (
        f"At 512 tokens and above, the final layer limits its output and feed-forward projections to the last {opt['tail_rows']} rows."
        if opt.get("tail_enabled")
        else "The final layer retains every row."
    )
    d.para(
        240,
        f"The transformer uses 4-bit weights, 8-bit embedding and output matrices, 16-bit keys and 8-bit values. Both paths share a 2,320-position arena and {a['cache_bytes'] / 2**20:,.0f} MiB of restored weights. The new path restores half-precision pairs and combines key and value staging with cache writes. {trim}",
        s=10.6,
        lead=14.5,
        bottom=307,
    )
    d.para(
        329,
        "The 16 English tasks cover technical work, reasoning, operations and writing. Each keeps its opening and final instruction while adding complete records. This changes both length and available information. The earlier study already used these prompts.",
        s=10.6,
        lead=14.5,
        bottom=379,
    )
    d.sub(402, "Token agreement in the two original cohorts")
    d.strip(
        423,
        [
            (f"{a['scalar_requests'] + code['scalar_requests']:,}", "SCALAR CONTROLS"),
            (f"{a['requests'] + code['requests']:,}", "TIMED RESPONSES"),
            (f"{a['matched_ids'] + code['matched_ids']:,}", "MATCHED OUTPUT IDS"),
        ],
    )
    d.para(
        526,
        "Every timed response matched its greedy, one-token-at-a-time control, which also matched the archived reference. The first end marker or a total of 48 IDs stops generation. Exact agreement preserves behavior on these inputs. It cannot establish factual accuracy or agreement with higher-precision weights.",
        bottom=585,
    )
    d.note(
        620,
        "Timing and power boundaries",
        f"Main rounds rotate input lengths and balance which version runs first. Model loading, compilation, tokenization and networking fall outside the inference windows. The game monitor flagged {a['game_windows'] + code['game_windows']} of {a['windows'] + code['windows']} windows. A quiet start cannot guarantee exclusive GPU access throughout a run.",
        bottom=700,
    )
    d.para(
        733,
        "The training experiment uses a separate six-block decoder with 320 channels and five attention heads. Its results cannot be transferred directly to Qwen3-8B.",
        s=10.6,
        lead=14.5,
        bottom=774,
    )


def pending(d):
    d.begin(
        "Measurement plan   /   Evidence pending",
        "Long prompts and full training",
        "Protocol only   /   No measured performance or energy results",
    )
    d.text(L, 130, "Long prompts and", 42, "h", M)
    d.text(L, 175, "full training", 42, "h", M)
    d.para(
        220,
        "GPU measurements are pending. This document describes the planned tests and what would count as evidence for each claim.",
        s=14,
        lead=20,
        f="m",
        bottom=272,
    )
    d.sub(309, "First-token latency and the full response")
    d.para(
        338,
        "Compare v2.3 with v2.4 on identical Qwen3-8B weights. Start every prompt with empty attention history in a resident engine. Keep the greedy decoder fixed and stop at the first end marker or 48 output IDs.",
        bottom=394,
    )
    d.table(
        416,
        [176, 157, 85, 91],
        [
            ["Planned cohort", "Input tokens", "Tasks", "Rounds"],
            ["Structured records", "128, 512, 1,024, 2,048", "16", "4"],
            ["Source excerpts", "128, 2,048", "8", "2"],
        ],
        ht=27,
    )
    d.para(
        529,
        "Measure time to the first token, the subsequent decode rate, complete request throughput and whole-board joules per output token. Compare all timed outputs with one-token-at-a-time controls and replay recorded decisions.",
        bottom=590,
    )
    d.note(
        632,
        "What would count as a useful change",
        "A shorter first-token wait can help even when decode speed stays flat. The full request stream shows how much that change matters in practice. A change in the board counter cannot identify energy consumed by one kernel.",
        bottom=744,
    )
    d.begin(
        "Measurement plan   /   Evidence pending",
        "A separate full-training test",
        "Protocol only   /   release24/training_verify.py     •     No training outcome claimed",
        "The planned pilot trains every parameter of a small byte decoder from a random start. Qwen3-8B is reserved for inference.",
    )
    d.sub(211, "Compare complete runs from the same starting point")
    d.para(
        240,
        "Pair four seeds across the previous single-update CUDA graph and a new grouped graph. Give both sides the same starting weights, batches and 640 optimizer updates. Include graph capture, validation, checkpoint writing and reload in elapsed time and board energy.",
        bottom=314,
    )
    d.sub(359, "Test quality at the same time")
    d.para(
        388,
        "Evaluate held-out documents with the same FP32 evaluator at initialization and every 80 updates. Record the first observed time at or below 2.5 and 2.0 nats per byte. A paired time ratio requires both methods to reach that target for every seed.",
        bottom=461,
    )
    d.para(
        484,
        "Require a final loss increase of at most 0.05 nats per byte in every pair. Report exact agreement of final weights, optimizer moments and training loss trajectories separately from the tolerance check.",
        bottom=548,
    )
    d.note(
        608,
        "What remains open",
        "Only measured runs can establish speed, energy use or loss for this software. The release report requires complete, audited inference and training records. These tests cannot establish the capabilities of proposed hardware.",
        bottom=737,
    )


def build(summary, output=REPORT):
    if summary is None and Path(output).resolve() == REPORT.resolve():
        raise ValueError("The protocol needs a separate filename")
    if summary is None:
        d = Report(output, TITLE + " | Protocol only", 2, "EVIDENCE PENDING")
        d.c.setSubject("Planned inference and training comparisons. No GPU results.")
        pending(d)
    else:
        a, code, t = (summary[k] for k in ("inference", "source", "training"))
        if (
            a["families"] != 16
            or code["families"] != 8
            or a["requests"] != 512
            or code["requests"] != 64
            or a["limit"] != 48
            or a["capacity"] != 2320
            or a["resamples"] != 10000
            or t["pairs"] != 4
            or t["steps"] != 640
            or any(len(a["lengths"][k]["rounds"]) != 4 for k in LENGTHS)
        ):
            raise ValueError("Unexpected design. Check protocol against measurements.")
        extras = [
            k for k in ("prefix", "extended", "replication", "long") if summary.get(k) is not None
        ]
        d = Report(output, TITLE, 7 + len(extras), "GPU SOFTWARE REPORT")
        d.c.setSubject("Qwen3-8B inference and full training on a separate byte decoder")
        cover(d, a, t, summary.get("prefix"))
        prefill(d, a)
        stream(d, a)
        energy(d, a, code)
        if "long" in extras:
            long_reviews(d, summary["long"])
        if "prefix" in extras:
            prefix(d, summary["prefix"])
        train(d, t)
        quality(d, t)
        if "extended" in extras:
            extended(d, summary["extended"], t)
        if "replication" in extras:
            replication(d, summary["replication"])
        methods(d, a, code)
    if d.errors:
        raise ValueError(d.errors)
    d.endpage()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pending", action="store_true", help="Write the separate protocol PDF only"
    )
    args = parser.parse_args()
    if args.pending:
        build(None, PROTOCOL)
    else:
        build(json.loads((HERE / "results/summary.json").read_bytes()))
