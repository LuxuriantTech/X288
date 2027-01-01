"""Document-local QKV projection reuse with exact prefix matching and separate timing."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
import threading
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "studies/context24")]
import bench24
import source24
import campaign24

N, CUT = 2048, 1536
SEED = 240241
INPUTS = HERE / "documents.json"
HEADINGS = (
    "Review question",
    "Question",
    "Code review question",
    "Consider this question",
    "Question for this review",
    "Answer this question about the code",
)
QUESTIONS = (
    "Which invariant matters most for correctness? Cite the identifiers that depend on it.",
    "Suggest one realistic boundary test. Give the input and explain the expected behavior.",
    "Which operation could dominate runtime? Explain how to measure its cost in this code.",
    "Summarize the data flow from inputs to results. Identify an error path.",
)


def build(tokenizer):
    from generate import chat_ids

    cases = []
    prefixes = {}
    for name, _, text in source24.sources():
        intro = f"Review the following source excerpt from {name}. Answer the question after the excerpt.\n\n"
        ids = tokenizer.encode(text, add_special_tokens=False).ids
        for j, q in enumerate(QUESTIONS):
            for heading in HEADINGS:
                end = "\n\n" + heading + "\n" + q
                guess = N - len(chat_ids(tokenizer, intro + end))
                for count in range(guess - 6, guess + 7):
                    snippet = tokenizer.decode(ids[:count], skip_special_tokens=False)
                    prompt = intro + snippet + end
                    seq = chat_ids(tokenizer, prompt)
                    if text.startswith(snippet) and len(seq) == N:
                        break
                else:
                    continue
                break
            else:
                raise ValueError(f"No {N}-token excerpt of {name}")
            key = f"{name}-{j}"
            cases.append(dict(id=key, family=name, task=j, heading=heading, prompt=prompt))
            prefixes[key] = seq
    return dict(cases=cases, prefixes=prefixes)


def verify_inputs(payload):
    by_file = {}
    expected = {f"{f}-{j}" for f, _ in source24.CASES for j in range(len(QUESTIONS))}
    sources = {f: s for f, _, s in source24.sources()}
    if (
        len(payload["cases"]) != 32
        or set(payload["prefixes"]) != expected
        or {q["id"] for q in payload["cases"]} != expected
    ):
        raise ValueError("Incomplete document workload")
    for row in payload["cases"]:
        key, name, j = row["id"], row["family"], row["task"]
        seq = payload["prefixes"][key]
        intro = f"Review the following source excerpt from {name}. Answer the question after the excerpt.\n\n"
        if row["heading"] not in HEADINGS:
            raise ValueError("Invalid heading")
        end = "\n\n" + row["heading"] + "\n" + QUESTIONS[j]
        prompt = row["prompt"]
        text = prompt[len(intro) : -len(end)]
        if (
            key != f"{name}-{j}"
            or prompt != intro + text + end
            or not text
            or not sources[name].startswith(text)
            or len(seq) != N
            or seq[0] != 151644
            or any(type(t) is not int or not 0 <= t < 151936 for t in seq)
        ):
            raise ValueError("Invalid source excerpt or formatted length")
        if by_file.setdefault(name, seq[:CUT]) != seq[:CUT]:
            raise ValueError("Missing common prefix")
    if (
        len(set(map(tuple, by_file.values()))) != 8
        or len(set(map(tuple, payload["prefixes"].values()))) != 32
    ):
        raise ValueError("Indistinct prompts or shared documents")


def schedule():
    for r in range(2):
        rng = random.Random(SEED + r)
        names = [name for name, _ in source24.CASES]
        rng.shuffle(names)
        for group in range(2):
            order = []
            for name in names[group * 4 : group * 4 + 4]:
                tasks = list(range(4))
                rng.shuffle(tasks)
                order.extend(f"{name}-{j}" for j in tasks)
            for arm in ("nova", "reuse") if (r + group) % 2 == 0 else ("reuse", "nova"):
                yield r, group, arm, order


class Document:
    """One trusted session, one slot. Program lifetimes and stream belong to the caller."""

    def __init__(self, miss, hit):
        self.miss = miss
        self.hit = hit
        self.lock = threading.Lock()
        self.key = None

    def clear(self):
        with self.lock:
            self.key = None

    def request(self, prefix, complete, limit=bench24.LIMIT):
        started = perf_counter_ns()
        if len(prefix) != N or any(type(x) is not int or not 0 <= x < 151936 for x in prefix):
            raise ValueError("Invalid document tokens")
        with self.lock:
            key = tuple(prefix[:CUT])
            hit = self.key == key
            self.key = None
            graph = self.hit if hit else self.miss
            overhead = perf_counter_ns() - started
            result = complete(graph, prefix, limit, "nova")
            self.key = key
            return dict(
                result,
                cache_hit=hit,
                lookup_ns=overhead,
                prefill_us=(round(result["prefill_us"] * 1000) + overhead) / 1000,
                wall_us=(round(result["wall_us"] * 1000) + overhead) / 1000,
            )


@contextmanager
def projections(engine, buffer, save):
    """Substitute only linear projections while capturing a document prefill graph."""
    from native import at

    gpu = engine.gpu
    route = {}
    for layer, weights in enumerate(engine.weights[4].layers):
        for kind in ("qkv", "attn", "pair", "down"):
            route[id(weights[kind])] = (layer, kind)
    original = engine.linear
    custom = "linear" in vars(engine)
    touched = set()

    def transfer(dst, src, size):
        return lambda: gpu.call("cuMemcpyDtoDAsync_v2", dst, src, size, gpu.stream)

    def zero(dst, size):
        return lambda: gpu.call("cuMemsetD8Async", dst, 0, size, gpu.stream)

    def linear(ops, wt, x, y, n, vec, threads, logits=False, *, cached=False):
        if n == 1:
            return original(ops, wt, x, y, n, vec, threads, logits, cached=cached)
        if n != N or vec or logits:
            raise ValueError("Unexpected document geometry")
        layer, kind = route[id(wt)]
        if (layer, kind) in touched:
            raise ValueError("Duplicate prefill projection")
        touched.add((layer, kind))
        size = 2 * CUT * wt.rows
        if kind == "qkv":
            if wt.rows != 6144:
                raise ValueError("Unexpected QKV geometry")
            block = at(buffer, layer * size)
        if save:
            original(ops, wt, x, y, n, vec, threads, cached=cached)
            if kind == "qkv":
                ops.append(transfer(block, y, size))
        else:
            # The full cuDNN attention plan consumes all Q,K,V rows. Earlier rows of
            # the other projections are unused, but clear them for the norm kernels.
            ops.append(transfer(y, block, size) if kind == "qkv" else zero(y, size))
            original(
                ops, wt, at(x, 2 * CUT * wt.cols), at(y, size), n - CUT, vec, threads, cached=cached
            )

    engine.linear = linear
    try:
        yield
        if len(touched) != 36 * 4:
            raise ValueError("Missing document projections")
    finally:
        if custom:
            engine.linear = original
        else:
            del engine.linear


def capture(engine, make):
    from device import bind, V, Z

    gpu = engine.gpu
    gpu.sigs["cuMemcpyDtoDAsync_v2"] = bind(gpu.d, "cuMemcpyDtoDAsync_v2", V, V, Z, V)
    size = 36 * 6144 * 2 * CUT
    buffer = gpu.alloc(size)
    with projections(engine, buffer, True):
        miss = make(N)
    with projections(engine, buffer, False):
        hit = make(N)
    return Document(miss, hit), size


def run(args, guard):
    with campaign24.resident(args.model_dir, (N,)) as (
        engine,
        tok,
        meter,
        config,
        graphs,
        make,
        stack,
    ):
        collect(args, guard, engine, tok, meter, config, graphs, make)


def collect(args, guard, engine, tok, meter, config, graphs, make):
    from live import complete

    payload = json.loads(INPUTS.read_bytes())
    verify_inputs(payload)
    k = next(iter(payload["prefixes"]))
    folder = args.folder
    if build(tok) != payload:
        raise ValueError("Tokenization drift")
    session, size = capture(engine, make)
    raw = dict(
        **config,
        cut=CUT,
        target=N,
        seed=SEED,
        projection_bytes=size,
        inputs_sha256=sha256(INPUTS.read_bytes()).hexdigest(),
        scalar={},
        windows=[],
    )

    def one(key, arm, limit=bench24.LIMIT):
        prefix = payload["prefixes"][key]
        if arm == "reuse":
            return session.request(prefix, complete, limit)
        row = complete(graphs[N, "base" if arm == "scalar" else "nova"], prefix, limit, arm)
        return dict(row, cache_hit=False, lookup_ns=0)

    for arm in ("scalar", "nova", "reuse", "reuse"):
        one(k, arm, 12)
    session.clear()
    print("Document warmup complete", size, flush=True)
    for key in payload["prefixes"]:
        raw["scalar"][key] = one(key, "scalar")
    partial = folder / "prefix.partial"
    campaign24.save(partial, raw)
    for r, group, arm, order in schedule():
        session.clear()
        row = campaign24.observe(meter, guard, order, lambda key: one(key, arm))
        row.update(round=r, group=group, method=arm, target=N)
        raw["windows"].append(row)
        campaign24.save(partial, raw)
        for j, (key, res) in enumerate(zip(order, row["responses"], strict=True)):
            if res["ids"] != raw["scalar"][key]["ids"] or res["cache_hit"] != (
                arm == "reuse" and j % 4 != 0
            ):
                raise ValueError(f"Document gate failed for {key} {arm}")
        print(r, group, arm, round(row["wall_ns"] / 1e9, 3), "s", flush=True)
    partial.replace(folder / "prefix.json")
