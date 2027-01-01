"""Rebuild the accessible, self-contained first-token figure from the release evidence."""

from html import escape
import json
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent


def render(data):
    groups = (
        ("Structured requests", "structured"),
        ("Source excerpts", "source"),
        ("Multi-file reviews", "long"),
    )
    rows = []
    for title, key in groups:
        for i, (k, row) in enumerate(
            sorted(data["inference"][key]["lengths"].items(), key=lambda e: int(e[0]))
        ):
            delta = row["delta"]
            rows.append(
                (title if i == 0 else "", f"{int(k):,}", delta["ttft_pct"], *delta["ttft_ci95"])
            )
    if len(rows) != 5:
        raise ValueError("Unexpected number of context lengths")
    width = 1120
    bound = max(2, 2 * ceil(max(abs(z) for r in rows for z in r[2:]) / 2))

    def x(v):
        return 656 + v * 209 / bound

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="483" viewBox="0 0 1120 483" role="img" aria-labelledby="title description">',
        '<title id="title">Time to first token on independent prompts</title>',
        '<desc id="description">Relative change from X288 v2.4 to v2.5. A dot left of zero means less time. Horizontal lines span a 95 percent paired interval. The adjacent tables give the numbers.</desc>',
        '<rect width="1120" height="483" fill="white" stroke="#b3b3b3" stroke-width="2"/>',
        '<g font-family="Arial, Helvetica, sans-serif" fill="#101010">',
    ]

    def text(x, y, value, size=18, weight=400, anchor="start"):
        svg.append(
            f'<text x="{x:.1f}" y="{y}" text-anchor="{anchor}" font-weight="{weight}" font-size="{size}">{escape(str(value))}</text>'
        )

    def line(x1, y1, x2, y2, stroke="#bcbcbc", w=1):
        svg.append(
            f'<path fill="none" stroke="{stroke}" stroke-width="{w}" d="M{x1:.2f} {y1} L{x2:.2f} {y2}"/>'
        )

    text(32, 45, "Time to first token", 32, 700)
    text(1086, 42, "X288   /   v2.5.0", 20, 700, "end")
    text(
        32,
        80,
        "Qwen3-8B · RTX 4070 Ti · Change from v2.4 for independent requests, with paired 95% intervals",
        19,
    )
    line(32, 101, 1088, 101, "#111", 2)
    for pos, title, anchor in (
        (32, "INPUT SET", "start"),
        (370, "TOKENS", "end"),
        (447, "FASTER", "start"),
        (865, "SLOWER", "end"),
        (1088, "CHANGE", "end"),
    ):
        text(pos, 132, title, 15, 700, anchor)
    for p in (-1, -0.5, 0, 0.5, 1):
        value = p * bound
        line(x(value), 174, x(value), 400, "#222" if p == 0 else "#dedede", 1.75 if p == 0 else 1)
        text(x(value), 163, f"{value:+g}%" if p else "0", 16, 400, "middle")
    for idx, (heading, n, v, lo, hi) in enumerate(rows):
        y = 198 + 45 * idx
        if heading:
            if idx:
                line(32, y - 23, 1088, y - 23)
            text(32, y + 7, heading, 20, 700)
        text(370, y + 7, n, 20, 400, "end")
        text(1088, y + 7, f"{v:+.2f}%", 20, 700, "end")
        line(x(lo), y, x(hi), y, "#333", 2.5)
        for end in (lo, hi):
            line(x(end), y - 6, x(end), y + 6, "#333", 2)
        svg.append(
            f'<circle cx="{x(v):.2f}" cy="{y}" r="6.5" stroke="#111" stroke-width="2.5" fill="{"white" if lo <= 0 <= hi else "#111"}"/>'
        )
    line(32, 403, 1088, 403, "#111", 2)
    text(
        32,
        433,
        "Open dots mark intervals that include zero. Each estimate compares the same tasks at the same length.",
        18,
    )
    text(
        32,
        460,
        "The three input sets use different questions. Every request starts with an empty attention cache.",
        18,
    )
    return "\n".join([*svg, "</g>", "</svg>", ""])


if __name__ == "__main__":
    data = json.loads((HERE / "results/summary.json").read_bytes())
    (HERE / "first-token.svg").write_text(render(data), encoding="utf-8", newline="\n")
