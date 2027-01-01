"""Build the English study from the audited context and training summaries.

Run python -B studies/context24/report24.py from the X288 source root.
Requires ReportLab and the bundled docs/book.py and IBM Plex files.
"""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "docs"))
from book import Page, L, RGT, M

TITLE = "X288 | Does the speedup hold on longer prompts?"
OUTPUT = HERE / "X288-Context-and-Training-EN.pdf"
LENGTHS = ("128", "512", "1024", "2048")


def pct(v):
    return f"{v:+.2f}%"


def interval(pair):
    return f"{pair[0]:+.1f} to {pair[1]:+.1f}"


def change(value, quantity):
    if abs(value) < 0.005:
        return f"{quantity} was essentially unchanged"
    return f"{quantity} {'rose' if value > 0 else 'fell'} by {abs(value):.2f}%"


class Study(Page):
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
        self.end(RGT, 39, "GPU SOFTWARE STUDY    /    01 JAN 2027", 8.6, "c")
        self.line(L, 52, RGT, lw=1.15)
        self.text(L, 79, tag.upper(), 9.2, "c", M)
        if intro:
            self.text(L, 119, title, 27, "h", M)
            self.para(147, intro, s=12, lead=16, f="m", bottom=181)
        self.line(L, 791, RGT, lw=0.85)
        self.text(L, 809, source, 8.35, "m", 421)
        self.end(RGT, 809, f"{self.p:02d}   /   {self.n:02d}", 8.6, "c")

    def strip(self, top, values):
        cell = M / len(values)
        self.box(L, top, M, 73, 0, 0)
        for i, (n, label) in enumerate(values):
            x = L + cell * i + 12
            self.text(x, top + 35, n, 23, "b", cell - 15, white=True)
            self.text(x, top + 56, label, 8.4, "c", cell - 15, white=True)

    def plots(self, rows):
        # Both panels use the same zero and scale. Values remain legible on paper.
        lo = min(0, *(min(r["delta"][k] for k in ("decode_pct", "e2e_pct")) for r in rows))
        hi = max(0, *(max(r["delta"][k] for k in ("decode_pct", "e2e_pct")) for r in rows))
        span = max(hi - lo, 0.01)
        self.text(L, 322, "Input IDs", 10, "m")
        for i, r in enumerate(rows):
            self.end(L + 51, 355 + 32 * i, f"{int(LENGTHS[i]):,}", 10.4, "c")
        for j, (label, key) in enumerate(
            [("Decode rate", "decode_pct"), ("Full request stream", "e2e_pct")]
        ):
            x = L + 76 + 223 * j
            self.text(x, 322, label, 11, "b")
            zero = x - 139 * lo / span
            self.line(zero, 332, zero, 462, 0.75)
            for i, row in enumerate(rows):
                y = 351 + 32 * i
                v = row["delta"][key]
                dx = v * 139 / span
                self.box(min(zero, zero + dx), y - 4, abs(dx), 8, 0.38 if j else 0, 0)
                self.end(x + 209, y + 4, pct(v), 10, "c", 66)
        self.line(L, 471, RGT)
        self.text(
            L,
            487,
            "v2.3.0 relative to the v2.2 W4 policy port. Right of zero means faster. Both charts share a scale.",
            9.5,
            "r",
            M,
        )


def cover(d, a, rows, t, source):
    d.begin(
        "01   /   Qwen3-8B on a GeForce RTX 4070 Ti",
        TITLE,
        "Context sweep   /   results/summary.json     •     Historical comparison   /   docs/EXPERIMENT23.md",
    )
    d.text(L, 130, "Does the speedup hold", 40, "h", M)
    d.text(L, 173, "on longer prompts?", 40, "h", M)
    last = rows[-1]["delta"]
    n = sum(r["delta"]["decode_pct"] > 0 for r in rows)
    answer = (
        "Decoding was faster at all four lengths."
        if n == 4
        else "No length showed a decode gain."
        if not n
        else f"Decoding was faster at {n} of 4 lengths on the structured tasks."
    )
    ci = last["decode_ci95"]
    qualifier = " The decode interval includes zero." if ci[0] <= 0 <= ci[1] else ""
    d.para(
        213,
        f"{answer} At 2,048 input tokens, {change(last['decode_pct'], 'decode throughput')} and {change(last['e2e_pct'], 'throughput including prompt processing')}.{qualifier}",
        s=13.1,
        lead=18,
        f="m",
        bottom=273,
    )
    d.line(L, 296, RGT, lw=1.2)
    d.plots(rows)
    d.sub(528, "What changed since the short-prompt test?")
    d.para(
        558,
        "The earlier 64 prompts ranged from 25 to 63 input tokens. Decoding was 12.41% faster and board energy per output token fell by 13.13%. The follow-up raised the answer limit to 256 tokens. Here the input grows sixteenfold while the answer limit stays at 48. Different tasks and GPU load limit comparisons with the earlier run.",
        bottom=614,
    )
    shared = (
        "A game shared the GPU during the study."
        if a["game_windows"]
        else "Other applications could share the GPU."
    )
    d.note(
        650,
        "How to read the energy results",
        shared
        + " The board counter includes competing work. The observed energy changes on page 4 cannot be assigned to X288 alone.",
        bottom=700,
    )
    d.note(
        734,
        "Further checks and a separate training pilot",
        f"On code, decoding changed by {pct(source['lengths']['2048']['delta']['decode_pct'])} at 2,048 tokens. Pages 5 to 7 examine the gap. Pages 8 and 9 cover training a separate {t['parameters']:,}-parameter decoder from scratch.",
        bottom=781,
    )


def decode(d, rows):
    d.begin(
        "02   /   Inference performance",
        "How fast did the model decode?",
        "Inference   /   lengths → methods, delta and rounds     •     Rates in generated token IDs per second",
        "The decode clock starts after the first token. It includes the time to propose, verify and commit the remaining tokens, including a stop marker when present.",
    )
    d.table(
        207,
        [66, 75, 74, 81, 135, 78],
        [["Input IDs", "v2.2 port", "v2.3", "Change", "95% interval (%)", "Wins / 16"]]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['decode_tps']:.2f}" for j in ("vector", "nova")),
                pct(r["delta"]["decode_pct"]),
                interval(r["delta"]["decode_ci95"]),
                r["delta"]["wins"],
            ]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=27,
        emph=(4,),
    )
    d.para(
        365,
        "Each win means v2.3 spent less time decoding one task across four rounds. The pooled rate divides total decoded tokens by total decode time. A few long tasks can therefore outweigh many small wins.",
        s=10.6,
        lead=14.5,
        bottom=405,
    )
    d.sub(435, "Does the result depend on a few tasks?")
    d.table(
        461,
        [70, 80, 80, 80, 80, 119],
        [["Input IDs", "Round 1", "Round 2", "Round 3", "Round 4", "Drop best three"]]
        + [
            [
                f"{int(k):,}",
                *[pct(q["delta"]["decode_pct"]) for q in r["rounds"]],
                pct(r["delta"]["drop3_pct"]),
            ]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=25,
    )
    d.para(
        610,
        "The final column removes the three tasks with the largest signed time savings at each length and recomputes the pooled change on the other 13. This sensitivity check uses the observed results to choose which tasks to drop.",
        bottom=654,
    )
    ci = rows[-1]["delta"]["decode_ci95"]
    verdict = (
        "includes zero"
        if ci[0] <= 0 <= ci[1]
        else "lies above zero"
        if ci[0] > 0
        else "lies below zero"
    )
    trend = rows[-1]["delta"]
    d.note(
        682,
        f"At 2,048 tokens the paired interval {verdict}",
        f"From 128 to 2,048 tokens, the decode advantage changed by {trend['vs128_pp']:+.2f} percentage points (95% interval {interval(trend['vs128_ci95_pp'])} points). We resampled 16 task families with replacement 10,000 times, keeping lengths, methods and rounds together. These intervals reflect task variation and cannot account for systematic shifts in competing load.",
        bottom=778,
    )


def latency(d, rows):
    d.begin(
        "03   /   Prompt processing and latency",
        "What did a full request cost?",
        "Inference   /   methods.ttft_ms, e2e_tps, mean_wall_ms and p95_wall_ms     •     Lower latency is better",
        "Time to first token measures how long the model spends reading the prompt and returning its first output. A faster decoder helps only after that wait.",
    )
    d.sub(214, "Time to first token and full-stream throughput")
    d.table(
        238,
        [66, 74, 74, 71, 77, 76, 71],
        [["Input IDs", "Port ms", "v2.3 ms", "Change", "Port IDs/s", "v2.3 IDs/s", "Change"]]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['ttft_ms']:.1f}" for j in ("vector", "nova")),
                pct(r["delta"]["ttft_pct"]),
                *(f"{r['methods'][j]['e2e_tps']:.2f}" for j in ("vector", "nova")),
                pct(r["delta"]["e2e_pct"]),
            ]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=26,
        emph=(4,),
    )
    d.para(
        393,
        "Each stream covers a complete window of 16 warm, sequential requests. The rate counts every output ID and includes time between requests. Loading, compilation, tokenization and network traffic fall outside this window.",
        s=10.7,
        lead=15,
        bottom=433,
    )
    d.sub(467, "Request latency in milliseconds")
    d.table(
        491,
        [63, 84, 84, 85, 85, 108],
        [["Input IDs", "Port mean", "v2.3 mean", "Port p95", "v2.3 p95", "v2.3 first token¹"]]
        + [
            [
                f"{int(k):,}",
                *(
                    f"{r['methods'][j][field]:,.1f}"
                    for field in ("mean_wall_ms", "p95_wall_ms")
                    for j in ("vector", "nova")
                ),
                f"{100 * r['methods']['nova']['ttft_ms'] / r['methods']['nova']['mean_wall_ms']:.1f}%",
            ]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=26,
    )
    d.para(
        643,
        "¹ Mean first-token time as a share of mean v2.3 request time. The 95th percentile (p95) describes the slower end of the 64 measured requests per method and length.",
        s=10,
        lead=14,
        bottom=678,
    )
    d.note(
        709,
        "Why input length can change the answer",
        f"At 2,048 tokens, {rows[-1]['changed_outputs']} of 16 scalar responses differed from their 128-token versions, and {rows[-1]['changed_lengths']} changed length. Within each row both methods produced the same output. Across rows the model may have done different amounts of decoding.",
        bottom=778,
    )


def energy(d, a, rows):
    d.begin(
        "04   /   Board energy",
        "How much energy did the GPU use?",
        "Inference   /   methods.j_per_id and rounds     •     NVML cumulative board energy, including other workloads",
        "The GPU counter covers a whole request window, from prompt processing through the final output read. Lower joules per output token means less board energy for the same responses.",
    )
    d.sub(215, "Observed joules per output token")
    d.table(
        240,
        [69, 89, 84, 82, 88, 97],
        [["Input IDs", "Port J/ID", "v2.3 J/ID", "Change", "IDs / round", "Stops / 16"]]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['j_per_id']:.3f}" for j in ("vector", "nova")),
                pct(r["delta"]["energy_pct"]),
                r["tokens"],
                r["eos"],
            ]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=26,
        emph=(4,),
    )
    d.para(
        391,
        "Each method emits the same number of IDs per round, including stop markers. For each method we divide the sum of four board energy readings by the total number of output IDs across all four rounds.",
        s=10.6,
        lead=14.6,
        bottom=430,
    )
    d.sub(459, "Change in board energy per token by round")
    d.table(
        483,
        [81, 107, 107, 107, 107],
        [["Input IDs", "Round 1", "Round 2", "Round 3", "Round 4"]]
        + [
            [f"{int(k):,}", *[pct(q["delta"]["energy_pct"]) for q in r["rounds"]]]
            for k, r in zip(LENGTHS, rows)
        ],
        ht=24,
    )
    savings = sum(q["delta"]["energy_pct"] < 0 for r in rows for q in r["rounds"])
    d.para(
        628,
        f"The v2.3 window used less energy in {savings} of 16 pairs. There are four pairs per length. Each meter reading spans 16 requests, so the data cannot support task-level energy estimates or a task-level confidence interval.",
        s=10.6,
        lead=14.5,
        bottom=668,
    )
    game = (
        f"Game detected at the boundary of {a['game_windows']} of 32 windows"
        if a.get("game_monitor", True)
        else "No game process monitor was active"
    )
    d.note(
        701,
        game,
        "A process check at the start or end of a window cannot tell us how busy the GPU was. Alternating the order helps balance timing effects. The counter cannot separate competing workloads from X288 or measure electricity drawn by the full computer.",
        bottom=776,
    )


def code_check(d, source, main):
    keys = ("128", "2048")
    rows = [source["lengths"][k] for k in keys]
    if any(row["cases"] != 8 for row in rows):
        raise ValueError("Expected eight repository excerpts at each length")
    d.begin(
        "05   /   Source code check",
        "Does the pattern recur on code?",
        "Source excerpts   /   source24.py and results/source-inputs.json     •     Two rounds per length",
        "Eight review questions use real excerpts from the X288 repository. For each file the question stays fixed and the excerpt grows from the beginning of the file until the formatted prompt reaches 128 or 2,048 tokens.",
    )
    d.sub(217, "Throughput in generated token IDs per second")
    d.table(
        242,
        [61, 76, 76, 69, 78, 78, 71],
        [
            [
                "Input IDs",
                "Port decode",
                "v2.3 decode",
                "Change",
                "Port stream",
                "v2.3 stream",
                "Change",
            ]
        ]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['decode_tps']:.2f}" for j in ("vector", "nova")),
                pct(r["delta"]["decode_pct"]),
                *(f"{r['methods'][j]['e2e_tps']:.2f}" for j in ("vector", "nova")),
                pct(r["delta"]["e2e_pct"]),
            ]
            for k, r in zip(keys, rows)
        ],
        ht=27,
        emph=(2,),
    )
    a = main["delta"]
    b = rows[-1]["delta"]
    d.para(
        349,
        f"At 2,048 input tokens the decode change was {pct(b['decode_pct'])} on code and {pct(a['decode_pct'])} on the structured tasks. Including prompt processing, the changes were {pct(b['e2e_pct'])} and {pct(a['e2e_pct'])}, respectively. The two sets use different questions and are reported separately.",
        bottom=404,
    )
    d.sub(438, "Board energy and stopping behavior")
    d.table(
        461,
        [77, 106, 106, 108, 112],
        [["Input IDs", "Port J/ID", "v2.3 J/ID", "Change", "Stops / 8"]]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['j_per_id']:.3f}" for j in ("vector", "nova")),
                pct(r["delta"]["energy_pct"]),
                r["eos"],
            ]
            for k, r in zip(keys, rows)
        ],
        ht=26,
    )
    d.para(
        566,
        f"The second round reversed both length and method order. All 64 timed responses matched the 16 scalar controls under the same 48-token cap. The game process appeared at the start or end of {source['game_windows']} of 8 windows. Each reading covers the entire board.",
        bottom=620,
    )
    d.note(
        656,
        "Why this is a limited cross-check",
        "Five Python files and three CUDA files cover model execution, validation and serving. A short excerpt may end partway through a function, while a longer one may reveal details needed for the answer. We measured timing and token identity. The review suggestions were never graded for correctness.",
        bottom=771,
    )


def crossover(d, paired, primary):
    keys = ("128", "2048")
    rows = [paired["lengths"][k] for k in keys]
    if (
        paired["requests"] != 128
        or paired["resamples"] != 10000
        or any(len(r["round_decode_pct"]) != 2 or len(r["tasks"]) != 16 for r in rows)
    ):
        raise ValueError("Unexpected crossover design")
    d.begin(
        "06   /   Exploratory crossover",
        "Does timing order matter?",
        "Crossover   /   paired24.py and results/summary.json     •     Two rounds, 16 task families per length",
        "After timing varied across the first windows, we ran both methods back to back on each prompt. The second round reversed their order. This shortens the gap between paired measurements on a shared GPU.",
    )
    d.sub(212, "Change in decode throughput with v2.3")
    d.table(
        237,
        [62, 70, 75, 74, 74, 154],
        [["Input IDs", "Primary", "Crossover", "Round 1", "Round 2", "Crossover 95% interval (%)"]]
        + [
            [
                f"{int(k):,}",
                pct(primary["lengths"][k]["delta"]["decode_pct"]),
                pct(r["delta"]["decode_pct"]),
                *[pct(v) for v in r["round_decode_pct"]],
                interval(r["delta"]["decode_ci95"]),
            ]
            for k, r in zip(keys, rows)
        ],
        ht=27,
        emph=(2,),
    )
    delta = rows[1]["delta"]["decode_pct"] - rows[0]["delta"]["decode_pct"]
    ci = rows[1]["delta"]["vs128_ci95_pp"]
    d.para(
        343,
        f"The primary and crossover columns pool four and two rounds respectively. In the crossover, the change in decode throughput shifted by {delta:+.2f} percentage points from 128 to 2,048 tokens (95% interval {interval(ci)} points). Each of 10,000 bootstrap samples kept both lengths, methods and rounds together within each task family.",
        s=10.7,
        lead=14.6,
        bottom=402,
    )
    d.sub(433, "Request throughput and decode wins")
    d.table(
        457,
        [63, 81, 81, 75, 101, 108],
        [["Input IDs", "Port IDs/s", "v2.3 IDs/s", "Change", "Task wins / 16", "Pair wins / 32"]]
        + [
            [
                f"{int(k):,}",
                *(f"{r['methods'][j]['request_tps']:.2f}" for j in ("vector", "nova")),
                pct(r["delta"]["request_pct"]),
                r["delta"]["wins"],
                r["delta"]["pair_wins"],
            ]
            for k, r in zip(keys, rows)
        ],
        ht=26,
    )
    d.para(
        560,
        "Request throughput divides all output IDs by summed request times. It includes prompt processing and excludes gaps between calls. A pair win means v2.3 decoded faster on one prompt in one round. A task win compares total decode time over both rounds.",
        s=10.7,
        lead=14.6,
        bottom=611,
    )
    d.note(
        642,
        "What this follow-up can establish",
        f"All {paired['matched_ids']:,} output IDs across 128 timed runs matched the original scalar controls. The game process appeared at the start or end of {paired['game_windows']} of 8 windows. Each window mixed both methods and lengths, so board energy cannot be split between them. The same 16 tasks were reused, and competing load could still change between calls.",
        bottom=770,
    )


def work(d, rows, history):
    d.begin(
        "07   /   Verifier workload",
        "How much work did v2.3 avoid?",
        "Replay   /   deterministic dispatch counts for a single pass     •     Timings pool all four rounds",
        "The decoder can keep several tokens after one verification call. The traces show how many calls were needed, even when another workload changed the time each call took.",
    )
    d.sub(205, "Calls to the verifier, one pass over the inputs")
    values = [
        [
            f"{int(k):,}",
            *[f"{row['methods'][j]['dispatches']:,}" for j in ("vector", "nova")],
            pct(row["delta"]["calls_pct"]),
            pct(row["delta"]["decode_pct"]),
        ]
        for k, row in zip(LENGTHS, rows)
    ]
    d.table(
        229,
        [119, 83, 83, 112, 112],
        [
            ["Input IDs", "Port calls", "v2.3 calls", "Call change", "Decode rate"],
            [
                "25 to 63 (prior)",
                f"{history['calls']['vector']:,}",
                f"{history['calls']['nova']:,}",
                pct(history["calls_pct"]),
                pct(history["decode_pct"]),
            ],
        ]
        + values,
        ht=23,
    )
    d.para(
        389,
        "The historical row covers 64 short inputs. Each new row covers 16 tasks. Compare counts within a row. The same calls and committed token counts recurred on every pass of each method.",
        s=10.6,
        lead=14.5,
        bottom=434,
    )
    d.sub(469, "Decode time per call and share spent reading the input")
    d.table(
        493,
        [78, 105, 105, 110, 111],
        [["Input IDs", "Port ms/call", "v2.3 ms/call", "Port prefill", "v2.3 prefill"]]
        + [
            [
                f"{int(k):,}",
                *[f"{row['methods'][j]['ms_per_dispatch']:.3f}" for j in ("vector", "nova")],
                *[
                    f"{100 * row['methods'][j]['ttft_ms'] / row['methods'][j]['mean_wall_ms']:.1f}%"
                    for j in ("vector", "nova")
                ],
            ]
            for k, row in zip(LENGTHS, rows)
        ],
        ht=24,
    )
    d.note(
        650,
        "Why fewer calls need not mean a faster answer",
        "Milliseconds per call divide total decode time by the number of calls. This includes scheduling, synchronization and controller overhead. The prefill share divides time to the first token by total request time. Reducing the number of verifier calls helps only the remaining part of a request. The GPU was shared throughout the comparison.",
        bottom=769,
    )


def replay_training(d, g):
    d.begin(
        "09   /   Training follow-up",
        "Can graph replay save more time?",
        "Graph replay   /   graph24.py and graph_audit.py     •     Separate runs with periodic validation",
        "We repeated the optimized training path with and without CUDA graph replay. Both paths use the same attention and optimizer. We measured the entire run, including capture and validation.",
    )
    d.sub(207, "Four paired seeds, including checkpoint reload")
    target = g["target_speedup"]

    def val(x):
        return f"{x:.3f}" if x is not None else "n/a"

    fields = [
        ("Full run, seconds", "complete_seconds"),
        ("Full run, board joules", "j"),
        ("First observed target, seconds", "target_seconds"),
        ("Final loss, nats per byte", "nll"),
    ]
    d.table(
        230,
        [249, 130, 130],
        [["Median by path", "B   /   Eager", "C   /   Replay"]]
        + [[label, val(g["eager_" + key]), val(g["graph_" + key])] for label, key in fields],
        ht=26,
    )
    d.para(
        389,
        f"The median paired full-run speed ratio B/C was {g['complete_speedup']:.3f}×. Replay finished sooner in {g['complete_wins']} of four pairs. Median paired board energy changed by {pct(-g['energy_saving_pct'])}. Each arm ran 640 updates, including the first steps needed before replay.",
        s=10.8,
        lead=15,
        bottom=440,
    )
    d.sub(470, "Time to a fixed validation loss")
    extras = ", ".join(
        (val(m["speedup"]) + "×" if m["speedup"] else "n/a") + f" at {m['nll']:.1f}"
        for m in g["secondary"]
    )
    verdict = (
        "The median paired time ratio B/C was " + val(target) + "×."
        if target is not None
        else "The data do not support a paired time estimate at this target."
    )
    d.para(
        501,
        f"We checked for a loss of {g['target_nll']:.1f} nats per byte or lower every {g['interval']} updates. The target was reached in {g['eager_hits']} of 4 eager runs and {g['graph_hits']} of 4 replay runs. {verdict} Two exploratory levels chosen after the first pilot pair and before this test gave paired speed ratios of {extras} nats per byte.",
        bottom=566,
    )
    quality = "passed" if g["quality_pass"] else "failed"
    d.note(
        596,
        f"The 0.05 loss tolerance check {quality}",
        f"The largest final loss difference C minus B was {g['max_delta_nll']:+.5f} nats per byte. The two paths ended with identical parameter bytes in {g['identical_finals']} of four pairs. This checks one small decoder and one schedule. The preceding experiment sampled board energy during updates. These measurements also include setup, validation and checkpoint work.",
        bottom=710,
    )
    d.para(
        731,
        f"The game was detected in {g['game_runs']} of 8 runs. Compare B with C within this experiment. Combining the speed ratios from the two training studies would mix different workloads.",
        s=10.6,
        lead=14.6,
        bottom=781,
    )


def training(d, t):
    d.begin(
        "08   /   Separate experiment",
        "Full training on a small model",
        "Training   /   train_audit.py and results/summary.json     •     One byte per token, 1,000 tokens per kTok",
        f"A {t['parameters']:,}-parameter decoder learned to predict the next byte in project documents and code. Every one of its {t['tensors']} parameter tensors received gradients and changed. Qwen3-8B was used only for inference.",
    )
    d.strip(
        202,
        [
            (f"{t['speedup']:.3f}×", "TRAINING RATE RATIO"),
            (pct(t["energy_saving_pct"]), "BOARD ENERGY SAVING"),
            (f"{t['delta_nll']:+.4f}", "LOSS CHANGE, NATS/BYTE"),
        ],
    )
    d.para(
        300,
        "A uses explicit attention and the foreach AdamW optimizer. B uses scaled dot-product attention (SDPA) and fused AdamW. Both use BF16 autocast with FP32 parameters. The figures above are median paired effects. Each column below gives separate medians.",
        s=10.7,
        lead=14.8,
        bottom=351,
    )
    fields = [
        ("Training rate, tokens/s", "tps", 0),
        ("Board energy, J/kTok", "j_per_ktok", 3),
        ("Update loop, seconds", "seconds", 2),
        ("Initialization through reload, seconds", "complete_seconds", 2),
        ("Held-out loss, nats/byte", "nll", 4),
    ]
    d.table(
        365,
        [258, 124, 127],
        [["Measure", "A   /   Explicit", "B   /   SDPA"]]
        + [
            [label, *[f"{t[j + '_' + key]:,.{dec}f}" for j in ("baseline", "optimized")]]
            for label, key, dec in fields
        ],
        ht=23,
    )
    d.para(
        525,
        f"B trained faster in {t['speed_wins']} of {t['pairs']} pairs ({t['speedup_min']:.3f}× to {t['speedup_max']:.3f}×). Board energy fell in {t['energy_wins']} pairs, with savings from {pct(t['energy_saving_min_pct'])} to {pct(t['energy_saving_max_pct'])}. Both cover the update loop only. From initialization through reload, the median paired time ratio A/B was {t['complete_speedup']:.3f}×. The game was detected in {t['game_runs']} of 8 runs.",
        s=10.6,
        lead=14.4,
        bottom=584,
    )
    passed = "passed" if t["quality_pass"] else "failed"
    d.note(
        615,
        f"The held-out loss check {passed}",
        f"The initial median loss was {t['initial_nll']:.4f} nats per byte. All runs improved on initialization. Across {t['val_tokens']:,} held-out targets, the largest paired B minus A loss was {t['max_delta_nll']:+.5f} against a +0.05 tolerance. The same FP32 evaluator reproduced each final loss after reloading the saved model.",
        bottom=692,
    )
    d.para(
        722,
        f"Each run used {t['steps']} updates of {t['batch']} sequences of {t['context']} bytes, or {t['tokens']:,} training targets sampled from {t['train_bytes']:,} bytes. Repeated exposure to a small corpus limits what this loss can tell us about general language quality or larger training runs.",
        s=10.6,
        lead=14.6,
        bottom=778,
    )


def protocol(d, a, source, paired):
    d.begin(
        "10   /   Methods and limits",
        "What the comparison establishes",
        "Study   /   results/summary.json     •     Background   /   docs/PROJECT23.md and DRAFT23.md",
        "All measurements come from software running on an existing GPU. They provide no measurement of a proposed chip, its power draw or its training capability.",
    )
    d.sub(207, "One model and two inference policies")
    d.para(
        236,
        "The v2.2 policy port (vector) and v2.3.0 (nova) share Qwen3-8B weights, 4-bit transformer matrices, 8-bit embeddings and output head, and a 16-bit key / 8-bit value cache. The arena grew from 512 to 2,320 positions for this study.",
        bottom=276,
    )
    d.para(
        297,
        f"The newer path combines Draft23 proposals, aligned W4 verification and weight reuse. The free-memory rule admitted {a['cache_bytes'] / 2**20:,.0f} MiB of restored weights here, against 1,008 MiB in the short-prompt run. The comparison cannot isolate each change’s contribution.",
        bottom=337,
    )
    d.sub(365, "What grows with the prompt")
    d.para(
        395,
        "Four tasks each cover technical work, reasoning, operations and writing. Each synthetic English case keeps its opening and final instruction. A deterministic search adds complete topical records to reach each formatted length without padding or truncation. New records can help or distract the model.",
        bottom=449,
    )
    d.para(
        477,
        "In each of four rounds, all lengths share a shuffled task order. Each length takes a turn in each time slot. Paired methods run in AB, BA, BA, AB order or its reverse. Every response stops at the first end marker or 48 output IDs.",
        bottom=518,
    )
    d.sub(548, "What passed verification")
    d.para(
        577,
        f"All {sum(t['matched_ids'] for t in (a, source, paired)):,} IDs across {sum(t['requests'] for t in (a, source, paired))} timed outputs matched {a['scalar_requests'] + source['scalar_requests']} scalar controls. The crossover reused the main inputs. Matching tokens establish agreement on these inputs. The answers can still be wrong or incomplete.",
        bottom=619,
    )
    d.note(
        655,
        "Training used a separate six-block decoder",
        "The model uses 320 channels, five attention heads and a feed-forward width of 1,280. Four pairs ran in AB, BA, BA, AB order with identical initial weights and batches within each pair. The update loop covers gradient clearing, forward and backward passes, optimizer steps and final synchronization on preloaded batches. Complete times exclude shared data preparation and warmup. Validation documents are held out. The board counter includes competing work.",
        bottom=771,
    )


def build(summary, output=OUTPUT):
    a, t = summary["inference"], summary["training"]
    rows = [a["lengths"][k] for k in LENGTHS]
    if (
        a["families"] != 16
        or a["requests"] != 512
        or a["scalar_requests"] != 64
        or a["limit"] != 48
        or a["capacity"] != 2320
        or t["pairs"] != 4
        or any(r["cases"] != 16 or len(r["rounds"]) != 4 for r in rows)
    ):
        raise ValueError("Study design differs from the report. Review the protocol first.")
    d = Study(output, TITLE, 10, "GPU SOFTWARE STUDY")
    d.c.setSubject("Paired inference over four input lengths and a separate full-training pilot")
    cover(d, a, rows, t, summary["source"])
    decode(d, rows)
    latency(d, rows)
    energy(d, a, rows)
    code_check(d, summary["source"], rows[-1])
    crossover(d, summary["paired"], a)
    work(d, rows, summary["history"])
    training(d, t)
    replay_training(d, summary["graph"])
    protocol(d, a, summary["source"], summary["paired"])
    if d.errors:
        raise ValueError(d.errors)
    d.endpage()


if __name__ == "__main__":
    build(json.loads((HERE / "results" / "summary.json").read_bytes()))
