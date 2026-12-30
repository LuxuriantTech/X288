"""Single-device backend. Keep the weights resident, bound cached graphs by shape."""

from collections import OrderedDict
from contextlib import ExitStack
from dataclasses import replace
from device import GPU
from engine import Engine
from generate import clipped
from model.profiles import load
from native import Libraries
from shape import SIZE
from study import make_route
from wide import Program
from live import complete


def encode_chat(tok, messages):
    blocks = []
    for m in messages:
        role, text = m["role"], m["content"]
        if role not in ("system", "assistant", "user") or "<|" in text or "|>" in text:
            raise ValueError("Invalid chat marker or role")
        blocks.append("<|im_start|>" + role + "\n" + text + "<|im_end|>\n")
    blocks.append("<|im_start|>assistant\n<think>\n\n</think>\n\n")
    return tok.encode("".join(blocks), add_special_tokens=False).ids


class Backend:
    def __init__(self, model_dir, method="v1"):
        if SIZE not in ("0.6B", "1.7B", "4B") or method not in ("v1", "live", "scalar"):
            raise ValueError("Select a W12 checkpoint and a supported serving method")
        self.method = method
        self.path = model_dir
        self.stack = ExitStack()
        self.graphs = OrderedDict()
        self.engine = None

    def __enter__(self):
        try:
            model = load(self.path)
            self.tok = model.tokenizer
            gpu = self.stack.enter_context(GPU())
            lib = self.stack.enter_context(Libraries(gpu))
            self.engine = Engine(lib, model, 2320, (12,), "k16v8", lanes=8)
            return self
        except BaseException:
            self.stack.close()
            raise

    def complete(self, messages, max_tokens):
        if self.engine is None:
            raise RuntimeError("Inactive backend")
        ids = encode_chat(self.tok, messages)
        n = len(ids)
        if not (4 <= n <= 2048 and type(max_tokens) is int and 1 <= max_tokens <= 256):
            raise ValueError("Out of range")
        if n not in self.graphs:
            if len(self.graphs) >= 2:
                old, program = self.graphs.popitem(last=False)
                program.close()
                self.engine.prefills.pop(old, None)
            route = make_route("w12kv8", n)
            if n < route.splits:
                route = replace(route, splits=4)
            self.graphs[n] = Program(self.engine, route, n, (2, 4, 8))
        self.graphs.move_to_end(n)
        result = complete(self.graphs[n], ids, max_tokens, self.method)
        words = clipped(result["ids"])
        stop = len(words) < max_tokens
        return dict(
            text=self.tok.decode(words, skip_special_tokens=True),
            prompt_tokens=n,
            completion_tokens=len(words) + int(stop),
            finish_reason="stop" if stop else "length",
        )

    def __exit__(self, *args):
        try:
            for graph in self.graphs.values():
                graph.close()
        finally:
            self.engine = None
            self.graphs.clear()
            self.stack.close()
