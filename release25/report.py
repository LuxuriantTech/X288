"""Build the English monochrome report from the audited v2.5.0 release summary.

Run python -B release25/report.py from the project root. ReportLab and the
repository's original IBM Plex files are required. No runtime or GPU is loaded.
"""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "docs"))
from book import Page, L, RGT, M

TITLE = "X288 v2.5.0 | Independent prompts and full training"
REPORT = HERE / "X288-v2.5.0-EN.pdf"
ARMS = ("v24", "v25")
# Keep the two 2,048-token populations separate throughout the report.
DESIGN = (
    ("structured", "1024", "Records", 16),
    ("structured", "2048", "Records", 16),
    ("source", "2048", "File", 8),
    ("long", "4096", "Bundle", 6),
    ("long", "8192", "Bundle", 6),
)


def pct(v):
    return "0.00%" if abs(v) < 0.005 else f"{v:+.2f}%"


def ci(pair):
    return f"{pair[0]:+.2f} to {pair[1]:+.2f}"


def effect(v):
    if abs(v) < 0.005:
        return "was nearly unchanged"
    return f"{'rose' if v > 0 else 'fell'} by {abs(v):.2f}%"


def by_arm(row, metric, places=2):
    return [f"{row['methods'][arm][metric]:,.{places}f}" for arm in ARMS]


def row_name(i):
    _, n, name, _ = DESIGN[i]
    return f"{name}   {int(n):,}"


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
        self.end(RGT, 39, self.cat + "     /     v2.5.0", 8.6, "c")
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

    def forest(self, top, rows):
        """Draw first-token intervals with a shared signed scale and direct labels."""
        intervals = [r["delta"]["ttft_ci95"] for r in rows]
        changes = [r["delta"]["ttft_pct"] for r in rows]
        low = min(0, *changes, *(v[0] for v in intervals))
        high = max(0, *changes, *(v[1] for v in intervals))
        span = max(high - low, 0.1)
        x0 = L + 110

        def x(v):
            return x0 + (v - low) * 295 / span

        self.text(L, top, "First-token latency relative to v2.4", 13, "b")
        self.end(RGT, top, "95% FAMILY INTERVALS", 8.3, "c")
        self.line(L, top + 11, RGT, lw=0.7)
        self.line(x(0), top + 20, x(0), top + 169, 0.6, [2, 2])
        for i, (bounds, v) in enumerate(zip(intervals, changes)):
            y = top + 32 + 31 * i
            self.text(L, y + 3.5, row_name(i), 10.1, "m", 100)
            self.line(x(bounds[0]), y, x(bounds[1]), lw=1.1)
            for bound in bounds:
                self.line(x(bound), y - 4, x(bound), y + 4, 0.75)
            self.box(x(v) - 3.2, y - 3.2, 6.4, 6.4, 0, 0)
            self.end(RGT, y + 3.5, pct(v), 10.5, "c", 73)
        self.line(L, top + 177, RGT)
        self.text(
            L,
            top + 196,
            "Input tokens follow the task name. Left of the dashed zero line means a shorter wait.",
            9.6,
            "r",
            M,
        )


def cover(d, rows, train):
    end = rows[-1]["delta"]
    d.begin(
        "Qwen3-8B   /   Independent prompts and full training",
        TITLE,
        "Release evidence   /   release25/results/summary.json     •     GPU software measurements",
    )
    d.text(L, 131, "Long prompts without", 39.5, "h", M)
    d.text(L, 175, "a shared prefix cache", 39.5, "h", M)
    d.para(
        214,
        f"On six 8,192-token code reviews, the first-token wait {effect(end['ttft_pct'])} with v2.5. Throughput over the full response stream {effect(end['e2e_pct'])}. Each request processed its entire prompt from scratch.",
        s=13,
        lead=17.5,
        f="m",
        bottom=272,
    )
    d.forest(306, rows)
    d.sub(545, "How much time did full training take?")
    d.para(
        574,
        f"On a separate {train['parameters']:,}-parameter byte model, median time for {train['steps']:,} updates went from {train['baseline_seconds']:.2f} to {train['optimized_seconds']:.2f} seconds. The median paired speed ratio was {train['speedup']:.3f}×. The timer includes initialization, validation and verified checkpoint reload.",
        bottom=632,
    )
    wins = sum(r["delta"]["e2e_pct"] > 0 for r in rows)
    d.note(
        672,
        "What this means for a stream of short replies",
        f"Full-stream throughput was higher in {wins} of 5 workload rows with a 48-token answer limit. Page 3 separates prompt processing from decoding. The tests measure software on an NVIDIA GeForce RTX 4070 Ti. They provide no measurement of X288 silicon.",
        bottom=766,
    )


def first_token(d, rows):
    d.begin(
        "Inference   /   First output",
        "How long was the initial wait?",
        "Inference   /   methods.ttft_ms and delta.ttft_ci95     •     Lower is better",
        "The model and execution graphs are already in memory. Timing starts with the request and ends when the first generated token is available to the host. Both versions start with an empty attention history.",
    )
    d.sub(210, "Mean time to first token in milliseconds")
    d.table(
        233,
        [103, 65, 65, 70, 137, 69],
        [["Task and tokens", "v2.4", "v2.5", "Change", "95% interval (%)", "Wins"]]
        + [
            [
                row_name(i),
                *by_arm(r, "ttft_ms", 1),
                pct(r["delta"]["ttft_pct"]),
                ci(r["delta"]["ttft_ci95"]),
                f"{r['delta']['ttft_wins']} / {r['cases']}",
            ]
            for i, r in enumerate(rows)
        ],
        ht=24,
        emph=(5,),
    )
    d.para(
        401,
        "A win means a lower total first-token time for one task over both rounds. Each interval comes from 10,000 paired resamples of task families. The resampling keeps both methods, lengths within each family and both rounds together.",
        s=10.6,
        lead=14.5,
        bottom=442,
    )
    d.sub(473, "Stability across rounds and tasks")
    d.table(
        495,
        [103, 87, 87, 122, 110],
        [["Task and tokens", "Round 1", "Round 2", "Drop best three", "p95 change"]]
        + [
            [
                row_name(i),
                *[pct(q["delta"]["ttft_pct"]) for q in r["rounds"]],
                pct(r["delta"]["ttft_drop3_pct"]),
                pct(r["delta"]["p95_ttft_pct"]),
            ]
            for i, r in enumerate(rows)
        ],
        ht=23,
    )
    d.para(
        656,
        "The sensitivity check removes the three tasks with the largest time savings, leaving only three in each bundle row. The 95th percentile (p95) describes the slow end of the observed first-token waits. Small samples make it sensitive to a single delay.",
        s=10.5,
        lead=14,
        bottom=701,
    )
    n = sum(r["delta"]["ttft_ci95"][0] <= 0 <= r["delta"]["ttft_ci95"][1] for r in rows)
    d.para(
        737,
        f"Zero falls inside {n} of the 5 intervals. These intervals describe variation among the selected tasks. They cannot rule out changes in background load, temperature or clock speed.",
        s=10.7,
        lead=14.5,
        f="m",
        bottom=776,
    )


def response(d, rows, plans):
    d.begin(
        "Inference   /   Response time",
        "How fast was generation?",
        "Inference   /   methods.decode_tps, e2e_tps, mean_wall_ms and p95_wall_ms",
        "Decode counts tokens after the first. The full stream counts every output token and includes reading each prompt, producing the answer and the gaps between sequential requests.",
    )
    d.sub(211, "Generated token IDs per second")
    d.table(
        234,
        [91, 72, 72, 65, 72, 72, 65],
        [
            [
                "Task and tokens",
                "v2.4 dec.",
                "v2.5 dec.",
                "Change",
                "v2.4 stream",
                "v2.5 stream",
                "Change",
            ]
        ]
        + [
            [
                row_name(i),
                *by_arm(r, "decode_tps"),
                pct(r["delta"]["decode_pct"]),
                *by_arm(r, "e2e_tps"),
                pct(r["delta"]["e2e_pct"]),
            ]
            for i, r in enumerate(rows)
        ],
        ht=24,
        emph=(5,),
    )
    last = rows[-1]
    method = last["methods"]["v25"]
    share = 100 * method["ttft_ms"] / method["mean_wall_ms"]
    grouped = sum(plan != "original" for plan in plans.values())
    d.para(
        402,
        f"During multi-token verification, v2.5 writes keys and values directly into the cache. A separate test selected grouped attention for {grouped} of 12 combinations of length and width. Selection required a median kernel time reduction above 2%.",
        s=10.6,
        lead=14.5,
        bottom=442,
    )
    d.sub(473, "Request times in milliseconds")
    d.table(
        495,
        [96, 72, 72, 72, 72, 125],
        [
            [
                "Task and tokens",
                "v2.4 mean",
                "v2.5 mean",
                "v2.4 p95",
                "v2.5 p95",
                "Request rate change",
            ]
        ]
        + [
            [
                row_name(i),
                *by_arm(r, "mean_wall_ms", 1),
                *by_arm(r, "p95_wall_ms", 1),
                pct(r["delta"]["request_pct"]),
            ]
            for i, r in enumerate(rows)
        ],
        ht=23,
    )
    d.para(
        658,
        "The final column divides total output tokens by summed request times before comparing versions. It excludes gaps between calls. The p95 columns are the 95th percentiles of individual request times.",
        s=10.6,
        lead=14.5,
        bottom=701,
    )
    savings = last["delta"]["top3_share_pct"]
    concentration = (
        f"Three reviews accounted for {savings:.1f}% of the decode time saved. "
        if savings is not None
        else ""
    )
    d.para(
        718,
        f"At 8,192 tokens, the first token took {share:.1f}% of mean v2.5 request time. "
        f"The paired 95% interval for the request rate change was {ci(last['delta']['request_ci95'])}%. "
        f"{concentration}With the three largest savings removed, the decode rate changed by "
        f"{pct(last['delta']['drop3_pct'])}.",
        s=10.7,
        lead=14.5,
        f="m",
        bottom=779,
    )


def energy(d, rows, coverage):
    d.begin(
        "Inference   /   Board energy and output checks",
        "What did the GPU board consume?",
        "Inference   /   methods.j_per_id and rounds     •     Whole GPU board measured via NVML",
        "Each window covers a complete set of requests at one length. We divided the total change in the board energy counter by all generated IDs, including any stop markers.",
    )
    d.sub(210, "Joules per output token")
    d.table(
        234,
        [102, 74, 74, 80, 90, 89],
        [["Task and tokens", "v2.4 J/ID", "v2.5 J/ID", "Change", "Round 1", "Round 2"]]
        + [
            [
                row_name(i),
                *by_arm(r, "j_per_id", 3),
                pct(r["delta"]["energy_pct"]),
                *[pct(q["delta"]["energy_pct"]) for q in r["rounds"]],
            ]
            for i, r in enumerate(rows)
        ],
        ht=24,
        emph=(5,),
    )
    savings = sum(q["delta"]["energy_pct"] < 0 for r in rows for q in r["rounds"])
    d.para(
        403,
        f"v2.5 used fewer board joules per output token in {savings} of 10 paired windows. The board counter includes competing work and excludes the rest of the computer. Two rounds per row support a descriptive comparison only.",
        s=10.8,
        lead=15,
        bottom=446,
    )
    d.sub(476, "Exactly matching outputs")
    d.strip(
        498,
        [
            (f"{coverage['scalar_requests']:,}", "SCALAR CONTROLS"),
            (f"{coverage['requests']:,}", "TIMED RESPONSES"),
            (f"{coverage['matched_ids']:,}", "MATCHED OUTPUT IDS"),
        ],
    )
    d.para(
        600,
        "Every measured reply matched its fresh greedy reference, generated one token at a time. Both paths stop at the first end marker or a total of 48 output IDs. A match verifies behavior on these prompts. It does not show that the answer is correct or complete.",
        bottom=658,
    )
    d.note(
        692,
        "How many answers ended on their own?",
        f"Across one pass over the {coverage['scalar_requests']} distinct inputs, {sum(r['eos'] for r in rows)} reached a stop marker. Work within each pair is matched exactly. Different input lengths can change the model’s response, so comparing rows also changes the work being timed.",
        bottom=774,
    )


def training(d, runs):
    d.begin(
        "Full training   /   Complete runs",
        "From random weights to reload",
        "Training and extended   /   Four paired seeds at each update budget     •     D is v2.4 and E is v2.5",
        "Both paths train the entire byte decoder with five updates per CUDA graph replay. The clock includes initialization, graph capture, validation, checkpoint writing and verified reload. It excludes shared warmup.",
    )
    d.sub(212, "Elapsed seconds and whole-board energy")
    d.table(
        235,
        [65, 73, 73, 63, 75, 75, 85],
        [["Updates", "D seconds", "E seconds", "D / E", "D joules", "E joules", "J saved (%)"]]
        + [
            [
                f"{t['steps']:,}",
                f"{t['baseline_seconds']:.3f}",
                f"{t['optimized_seconds']:.3f}",
                f"{t['speedup']:.3f}×",
                f"{t['baseline_j']:,.1f}",
                f"{t['optimized_j']:,.1f}",
                pct(t["energy_saving_pct"]),
            ]
            for t in runs
        ],
        ht=26,
    )
    d.para(
        338,
        "Times and joules are medians for each version. The ratio and savings columns use the median of four paired comparisons. A ratio above 1 means E finished sooner. Positive savings mean E used fewer joules.",
        s=10.6,
        lead=14.5,
        bottom=383,
    )
    d.sub(410, "Did the change hold across seeds?")
    d.table(
        433,
        [68, 61, 93, 93, 97, 97],
        [["Seed", "Order", "640 ratio", "1,280 ratio", "640 saving", "1,280 saving"]]
        + [
            [
                short["seed"],
                "".join(short["order"]),
                f"{short['speedup']:.3f}×",
                f"{long['speedup']:.3f}×",
                pct(short["energy_saving_pct"]),
                pct(long["energy_saving_pct"]),
            ]
            for short, long in zip(*(t["pair_details"] for t in runs), strict=True)
        ],
        ht=23,
    )
    d.para(
        572,
        "The longer runs restart from the same four seeds and repeat the original 640-update sequence before taking 640 additional steps. These paired schedules test duration on the same corpus. They provide four distinct initializations in total.",
        s=10.6,
        lead=14.5,
        bottom=617,
    )
    d.note(
        656,
        "Which work changed?",
        "v2.5 batches intermediate validation, collects audit data in fewer transfers and restores the checkpoint into a fresh model without first filling it with random weights. The training graph keeps its update budget. A shorter complete run can therefore reflect less time spent on checks and reload.",
        bottom=768,
    )


def targets(d, runs):
    d.begin(
        "Full training   /   Quality and progress",
        "Time to a measured loss target",
        "Training and extended   /   targets, max_scorer_error and pair_details     •     Lower loss is better",
        "Validation checks the next-byte loss on held-out documents every 80 updates. Times start at model initialization and end at the first qualifying check. There is no interpolation between checks.",
    )

    def fmt(v, unit=""):
        return "n/a" if v is None else f"{v:.3f}{unit}"

    lines = []
    for t in runs:
        for goal in ("2.5", "2.0"):
            q = t["targets"][goal]
            lines.append(
                [
                    f"{t['steps']:,}",
                    goal,
                    f"{q['baseline_hits']} / 4",
                    f"{q['optimized_hits']} / 4",
                    fmt(q["baseline_seconds"]),
                    fmt(q["optimized_seconds"]),
                    fmt(q["speedup"], "×"),
                ]
            )
    d.sub(212, "First observed time at or below each target")
    d.table(
        235,
        [66, 75, 62, 62, 84, 84, 76],
        [["Updates", "Nats/byte", "D hits", "E hits", "D seconds", "E seconds", "D / E"]] + lines,
        ht=24,
    )
    d.para(
        379,
        "We report a median time only when all four seeds reach the target for that version. A paired ratio requires all four pairs. An unavailable value is marked n/a. The common scoring schedule limits how precisely a crossing can be timed.",
        s=10.7,
        lead=14.5,
        bottom=424,
    )
    d.sub(454, "Final held-out loss in nats per byte")
    d.table(
        477,
        [72, 81, 81, 96, 93, 86],
        [["Updates", "D median", "E median", "Max E minus D", "Exact weights", "Loss check"]]
        + [
            [
                f"{t['steps']:,}",
                f"{t['baseline_nll']:.5f}",
                f"{t['optimized_nll']:.5f}",
                f"{t['max_delta_nll']:+.5f}",
                f"{t['identical_finals']} / 4",
                "Passed" if t["quality_pass"] else "Failed",
            ]
            for t in runs
        ],
        ht=25,
    )
    d.para(
        578,
        "Every pair must keep the increase in final loss at or below 0.05 nats per byte. The original FP32 evaluator checks the initial, final and reloaded model. Weight identity is a separate, stricter check.",
        s=10.7,
        lead=14.5,
        bottom=625,
    )
    error = max(t["max_scorer_error"] for t in runs)
    d.note(
        665,
        "Do the two scoring paths agree?",
        f"E scores all 95 validation windows together. At the final check and within 0.0001 of either target, the original evaluator also runs. The largest absolute difference at these checks was {error:.3g} nats per byte, against a 0.0001 tolerance. Other intermediate scores use the batched calculation.",
        bottom=769,
    )


def resources(d, runs):
    short, long = runs
    d.begin(
        "Full training   /   Resource use",
        "Where did training time go?",
        "Training and extended   /   Complete-run timers and maximum allocated memory",
        "The same seeds, batches, optimizer and update sequence keep the comparison paired. The timing breakdown covers selected parts of each complete run. Other costs remain inside the total.",
    )
    d.sub(211, "Selected costs at each update budget")
    lines = []
    for name, key, places, scale in [
        ("Full run, s", "seconds", 3, 1),
        ("Graph capture, ms", "capture_seconds", 1, 1000),
        ("Checkpoint and reload, ms", "checkpoint_seconds", 1, 1000),
        ("Peak memory, MiB", "peak_mib", 1, 1),
    ]:
        lines.append(
            [
                name,
                *[
                    f"{t[arm + '_' + key] * scale:,.{places}f}"
                    for t in runs
                    for arm in ("baseline", "optimized")
                ],
            ]
        )
    d.table(
        235,
        [174, 81, 81, 86, 87],
        [["Measure", "D / 640", "E / 640", "D / 1,280", "E / 1,280"]] + lines,
        ht=25,
    )
    d.para(
        386,
        "Times are medians. Memory is the highest peak allocation across the four runs for each version. A larger validation batch can trade extra memory for less elapsed time. The measurements combine all changes in E.",
        s=10.7,
        lead=14.5,
        bottom=429,
    )
    d.sub(458, "What stayed identical across each pair?")
    d.table(
        481,
        [96, 120, 139, 154],
        [["Updates", "Final weights", "AdamW moments", "Per-step loss traces"]]
        + [
            [
                f"{t['steps']:,}",
                *[
                    f"{t['identical_' + field]} / 4"
                    for field in ("finals", "moments", "loss_traces")
                ],
            ]
            for t in runs
        ],
        ht=25,
    )
    d.para(
        582,
        f"All {short['tensors']} parameter tensors received gradients and changed. The decoder uses six blocks, five attention heads and 320 channels. Each update uses {short['batch']} sequences of {short['context']} bytes. The two budgets cover {short['tokens']:,} and {long['tokens']:,} target bytes per run.",
        s=10.6,
        lead=14.5,
        bottom=626,
    )
    d.note(
        665,
        "Limits of this training result",
        f"The sampler repeatedly draws from {short['train_bytes']:,} bytes of project documents and code. Validation uses {short['val_tokens']:,} held-out targets. The measurements apply to full training of this small decoder. They cannot establish general language quality or the cost of training Qwen3-8B.",
        bottom=768,
    )


def methods(d, inference, admission):
    rt = inference["runtime"]
    opt = rt["optimizer"]["v25"]
    d.begin(
        "Methods and scope   /   Inference",
        "What changed between versions?",
        "Evidence   /   release25/protocol25.py, replay25.py and train_verify25.py",
        "The two versions share one resident Qwen3-8B engine with 8,464 positions, 4-bit transformer weights, 8-bit embedding and output matrices, 16-bit keys and 8-bit values.",
    )
    d.sub(210, "What the engine keeps between requests")
    d.strip(
        231,
        [
            (f"{rt['cache_bytes'] / 2**20:,.0f} MiB", "SHARED WEIGHT CACHE"),
            (f"{opt['extra_weight_bytes'] / 2**20:,.0f} MiB", "EXTRA v2.5 WEIGHTS"),
            ("0", "PROMPT TOKENS REUSED"),
        ],
    )
    fast = (
        "During input processing, v2.5 assigns one warp to each query or key head and reads four activation values together in the gated feed-forward operation."
        if opt["fast"]
        else "The optional head and activation kernels were disabled for this run."
    )
    d.para(
        331,
        f"{fast} Both versions follow the same greedy verification policy. Weight caching retains restored model matrices. It stores no previous prompt or answer.",
        s=10.8,
        lead=15,
        bottom=383,
    )
    d.sub(409, "Three workloads with different questions")
    d.note(
        442,
        "Records   /   16 families",
        "Synthetic English tasks combine an opening case with a final instruction. Longer versions add whole records. The additional content can help or distract the model.",
        bottom=504,
    )
    d.note(
        534,
        "File   /   8 reviews",
        "A review question precedes an excerpt from one Python or CUDA file. This row provides a second workload at 2,048 tokens. It uses different tasks from the records row.",
        bottom=599,
    )
    d.note(
        628,
        "Bundle   /   6 reviews",
        "Each review ends with a question about several concatenated files. The same question follows more code at 8,192 tokens. Files can recur across bundles.",
        bottom=687,
    )
    checks = sum(phase["checks"] for phase in admission.values())
    d.para(
        714,
        f"Both rounds use fresh timings on archived prompts. Round two reverses length and method order. Inference excludes loading, compilation, tokenization and networking. Across four phases the monitor ran {checks:,} process checks. A quiet start cannot guarantee exclusive GPU access.",
        s=10.5,
        lead=14,
        bottom=777,
    )


def build(summary, output=REPORT):
    inference = summary["inference"]
    coverage = inference["coverage"]
    rows = [inference[group]["lengths"][n] for group, n, _, _ in DESIGN]
    runs = [summary["training"], summary["extended"]]
    if (
        coverage["requests"] != 208
        or coverage["scalar_requests"] != 52
        or coverage["windows"] != 20
        or inference["runtime"]["limit"] != 48
        or inference["runtime"]["capacity"] != 8464
        or any(
            r["cases"] != item[3]
            or len(r["rounds"]) != 2
            or inference[item[0]]["resamples"] != 10000
            for r, item in zip(rows, DESIGN)
        )
        or [t["steps"] for t in runs] != [640, 1280]
        or any(t["pairs"] != 4 or t["interval"] != 80 for t in runs)
        or any(
            (a["seed"], a["order"]) != (b["seed"], b["order"])
            for a, b in zip(*(t["pair_details"] for t in runs), strict=True)
        )
    ):
        raise ValueError("Study design differs from the report. Review the audited summary.")
    d = Report(output, TITLE, 8, "GPU SOFTWARE REPORT")
    d.c.setSubject("Independent Qwen3-8B requests and full training of a small byte decoder")
    cover(d, rows, runs[0])
    first_token(d, rows)
    response(d, rows, inference["runtime"]["decode"])
    energy(d, rows, coverage)
    training(d, runs)
    targets(d, runs)
    resources(d, runs)
    methods(d, inference, summary["admission"])
    if d.errors:
        raise ValueError(d.errors)
    d.endpage()


if __name__ == "__main__":
    build(json.loads((HERE / "results/summary.json").read_bytes()))
