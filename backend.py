"""Single-device backend. Keep the weights resident, bound cached graphs by shape."""

from collections import OrderedDict
from contextlib import ExitStack
from device import GPU
from engine import Engine
from generate import clipped
from model.profiles import load
from native import Libraries
from shape import SIZE
from cache23 import profile, prepare, serving_route
from wide import Program, DecodeBank
import coach22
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


SHAPE_LIMIT = 8


class Backend:
    def __init__(self, model_dir, method="nova"):
        if SIZE not in ("0.6B", "1.7B", "4B", "8B") or method not in (
            "nova",
            "draft",
            "vector",
            "prior",
            "width",
            "adaptive",
            "v1",
            "live",
            "scalar",
        ):
            raise ValueError("Select a supported checkpoint and a supported serving method")
        self.method = method
        self.shape_limit = SHAPE_LIMIT
        self.path = model_dir
        self.stack = ExitStack()
        self.graphs = OrderedDict()
        self.engine = None

    def __enter__(self):
        try:
            model = load(self.path)
            self.tok = model.tokenizer
            self.revision = model.revision
            gpu = self.stack.enter_context(GPU())
            lib = self.stack.enter_context(Libraries(gpu))
            self.engine = Engine(lib, model, 2320, (profile(SIZE),), "k16v8", lanes=8)
            if self.method == "nova":
                prepare(self.engine, profile(SIZE))
            variant = self.method if self.method in ("prior", "vector", "draft", "nova") else "base"
            self.bank = self.stack.enter_context(DecodeBank(self.engine, variant=variant))
            return self
        except BaseException:
            self.stack.close()
            raise

    def complete(self, messages, max_tokens, *, math=False):
        if self.engine is None:
            raise RuntimeError("Inactive backend")
        if math:
            if (
                len(messages) != 1
                or messages[0]["role"] != "user"
                or type(max_tokens) is not int
                or max_tokens < 48
            ):
                raise ValueError("Expected one math question and at least 48 tokens")
            messages = coach22.messages(messages[0]["content"])
        ids = encode_chat(self.tok, messages)
        n = len(ids)
        if not (4 <= n <= 2048 and type(max_tokens) is int and 1 <= max_tokens <= 256):
            raise ValueError("Out of range")
        if n not in self.graphs:
            if len(self.graphs) >= self.shape_limit:
                old, program = self.graphs.popitem(last=False)
                program.close()
                self.engine.prefills.pop(old, None)
            route = serving_route(SIZE, n, self.method)
            self.graphs[n] = Program(self.engine, route, n, (2, 4, 8), bank=self.bank)
        self.graphs.move_to_end(n)
        result = complete(self.graphs[n], ids, max_tokens, self.method)
        words = clipped(result["ids"])
        stop = len(words) < max_tokens
        text = self.tok.decode(words, skip_special_tokens=True)
        if math:
            value = coach22.answer(text) if stop else None
            text = value if value is not None else "[no integer answer]"
        return dict(
            text=text,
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
