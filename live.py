"""Greedy decoding through the first end marker. Each policy observes the same stop rule."""

from time import perf_counter_ns
import numpy as np
from adaptive import LiveWidth
from controller import Controller
from width22 import Width22
from engine import require

EOS = (151643, 151645)


def complete(graph, prefix, limit, method):
    require(
        method in ("scalar", "v1", "live", "adaptive", "width", "prior", "vector", "draft", "nova")
        and not graph.parallel,
        "Unknown chat path",
    )
    variant = graph.bank.variant if graph.bank is not None else "base"
    require(
        variant == (method if method in ("prior", "vector", "draft", "nova") else "base"),
        "Mismatched graph and policy",
    )
    e = graph.e
    trace = []
    policy = (
        Width22()
        if method in ("width", "prior", "vector", "draft", "nova")
        else Controller()
        if method == "adaptive"
        else LiveWidth()
    )

    def header():
        if graph.bank is not None and graph.bank.pinned:
            e.gpu.sync()
            h = graph.bank.status
        else:
            h = e.gpu.read(e.ctl, (8,), np.int32)
        if h[2]:
            raise ArithmeticError("Device error")
        return int(h[0]), int(h[3]), int(h[6]), int(h[7])

    start = perf_counter_ns()
    graph.begin([prefix], limit, stop=True)
    pos, token, _, _ = header()
    goal = graph.goal
    graph.goal = None
    require(pos == graph.n and e.owner is graph, "Initial position")
    first = perf_counter_ns()
    hot = False
    while pos < goal and token not in EOS:
        left = goal - pos
        if method == "scalar":
            width = 1
        elif method in ("live", "adaptive", "width", "prior", "vector", "draft", "nova"):
            width = policy.choose(left)
        else:
            width = min(8 if hot else 4, 8 if left > 4 else 4 if left > 2 else 2)
        graph.graphs[width]()
        next_pos, token, n, overlap = header()
        committed = next_pos - pos
        require(
            0 < committed <= min(width, left) and (width == 1 or committed == n), "Invalid commit"
        )
        trace.append([width, committed, overlap if width > 1 else 0])
        if method == "live":
            policy.observe(width, committed)
        elif method in ("adaptive", "width", "prior", "vector", "draft", "nova"):
            policy.observe(width, committed, overlap if width > 1 else 0)
        hot = committed == width
        pos = next_pos
    end = perf_counter_ns()
    ids = graph.finish(pos - graph.n + 1)[0]
    done = perf_counter_ns()
    require(ids[-1] == token and not any(i in EOS for i in ids[:-1]), "Incorrect termination")
    return dict(
        ids=ids,
        prefill_us=(first - start) / 1e3,
        decode_us=(end - first) / 1e3,
        wall_us=(done - start) / 1e3,
        trace=trace,
    )
