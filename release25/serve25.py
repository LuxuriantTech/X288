"""Loopback-only v2.5 chat service with 8,192 formatted input tokens."""

import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from urllib import request, error

import protocol25 as spec
import decode25
import long24
import prefill24
import prefill25
import probe21

MAX_INPUT = 8192
MAX_OUTPUT = 256


def open_local(backend, port):
    import serve

    class Handler(serve.Handler):
        def dispatch(self):
            try:
                return super().dispatch()
            except serve.Invalid as exc:
                if "2048-token prompt limit" in str(exc):
                    raise serve.Invalid(
                        "Check content and the 8192-token formatted prompt limit."
                    ) from None
                raise

    local = serve.LocalServer(backend, port)
    local.RequestHandlerClass = Handler
    return local


class Session:
    """One CUDA owner. The cache holds executable graphs only, never prompt contents."""

    def __init__(self, engine, tok, local, plans, guard, limit=5):
        self.engine, self.tokenizer, self.local, self.plans = engine, tok, local, plans
        self.guard = guard
        self.limit = limit
        self.programs = OrderedDict()

    def close(self):
        while self.programs:
            self.evict()

    def evict(self):
        n, (stack, _) = self.programs.popitem(last=False)
        stack.close()
        self.engine.prefills.pop(n, None)

    def program(self, n):
        from wide import Program
        from cache23 import serving_route

        if n not in self.programs:
            if len(self.programs) >= self.limit:
                self.evict()
            with ExitStack() as stack:
                bank = decode25.bind_bank(self.engine, self.local, self.plans, n, stack)
                with prefill25.install(self.engine):
                    program = stack.enter_context(
                        Program(
                            self.engine, serving_route("8B", n, "nova"), n, (2, 4, 8), bank=bank
                        )
                    )
                self.programs[n] = (stack.pop_all(), program)
        self.programs.move_to_end(n)
        return self.programs[n][1]

    def complete(self, messages, max_tokens, *, math=False):
        from backend import encode_chat, coach22
        from generate import clipped
        from live import complete

        self.guard.poll()
        if math:
            if len(messages) != 1 or messages[0]["role"] != "user" or max_tokens < 48:
                raise ValueError("Invalid math request")
            messages = coach22.messages(messages[0]["content"])
        ids = encode_chat(self.tokenizer, messages)
        if not (
            4 <= len(ids) <= MAX_INPUT and type(max_tokens) is int and 1 <= max_tokens <= MAX_OUTPUT
        ):
            raise ValueError("Prompt or answer outside limits")
        result = complete(self.program(len(ids)), ids, max_tokens, "nova")
        self.guard.poll()
        words = clipped(result["ids"])
        stopped = len(words) < max_tokens
        text = self.tokenizer.decode(words, skip_special_tokens=True)
        if math:
            value = coach22.answer(text) if stopped else None
            text = value if value is not None else "[no integer answer]"
        return dict(
            text=text,
            prompt_tokens=len(ids),
            completion_tokens=len(result["ids"]),
            finish_reason="stop" if stopped else "length",
        )


def fixtures():
    for row in spec.bench24.load_inputs()["cases"]:
        if row["family"] == "paging" and row["target"] in (1024, 2048):
            yield row["id"], row["prompt"]
    head, text, tail = long24.bundle("attention")
    frozen = long24.frozen()
    for n in long24.LENGTHS:
        key = f"attention-{n}"
        info = frozen[key]
        yield key, head + text[: info["chars"]] + tail.replace("Review question", info["heading"])


def verify(api, raw):
    checks = probe21.check(api["original"], "8B")
    if api["oversize_status"] != 400 or api["input_limit"] != MAX_INPUT:
        raise ValueError("Missing length boundary")
    for item, (key, _) in zip(api["replies"], fixtures(), strict=True):
        ids = raw["scalar"][key]["ids"]
        n = int(key.split("-")[-1])
        usage = dict(prompt_tokens=n, completion_tokens=len(ids), total_tokens=n + len(ids))
        if (
            item["key"] != key
            or item["usage"] != usage
            or item["finish"] != ("stop" if ids[-1] in (151643, 151645) else "length")
            or item["scalar_sha256"] != sha256(item["text"].encode()).hexdigest()
        ):
            raise ValueError("Unexpected HTTP result " + key)
        checks += 1
    return checks + 1


def smoke(backend, raw):
    """Run the actual handler after all measured windows, without keeping any server open."""
    from generate import clipped
    import serve

    with open_local(backend, 0) as http, ThreadPoolExecutor(max_workers=1) as pool:

        def client():
            try:
                original = probe21.run(http.server_port)
                probe21.check(original, "8B")
                opener = request.build_opener(request.ProxyHandler({}))

                def send(prompt):
                    payload = dict(
                        model=serve.MODEL,
                        temperature=0,
                        max_tokens=spec.LIMIT,
                        messages=[dict(role="user", content=prompt)],
                    )
                    req = request.Request(
                        f"http://127.0.0.1:{http.server_port}/v1/chat/completions",
                        data=json.dumps(payload).encode(),
                        headers={"Content-Type": "application/json"},
                    )
                    with opener.open(req, timeout=90) as res:
                        return json.load(res)

                rows = []
                for key, prompt in fixtures():
                    data = send(prompt)
                    reply = data["choices"][0]
                    rows.append(
                        dict(
                            key=key,
                            text=reply["message"]["content"],
                            usage=data["usage"],
                            finish=reply["finish_reason"],
                        )
                    )
                try:
                    send(prompt + " extra input")
                except error.HTTPError as exc:
                    status = exc.code
                    if "8192-token" not in json.load(exc)["error"]["message"]:
                        raise ValueError("Boundary error")
                    exc.close()
                else:
                    raise ValueError("Oversized input accepted")
                return dict(
                    original=original, replies=rows, oversize_status=status, input_limit=MAX_INPUT
                )
            finally:
                http.shutdown()

        pending = pool.submit(client)
        http.serve_forever(poll_interval=0.1)
        evidence = pending.result()
    for item in evidence["replies"]:
        ids = raw["scalar"][item["key"]]["ids"]
        expected = backend.tokenizer.decode(clipped(ids), skip_special_tokens=True)
        if item["text"] != expected:
            raise ValueError("API token decode mismatch")
        item["scalar_sha256"] = sha256(expected.encode()).hexdigest()
    verify(evidence, raw)
    return evidence


if __name__ == "__main__":
    from idle25 import Guard
    from campaign24 import resident
    import serve

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--monitor", required=True)
    p.add_argument("--also-monitor", action="append", default=[])
    p.add_argument("--port", default=8288, type=int)
    p.add_argument("--calibration", type=Path, help="Use a local calibration for the same GPU")
    args = p.parse_args()
    if not 1 <= args.port <= 65535:
        p.error("Invalid port")
    serve.DASHBOARD = Path(__file__).with_name("dashboard.html")
    with (
        Guard(args.monitor, False, args.also_monitor) as guard,
        resident(args.model_dir, (), spec.CAPACITY) as state,
    ):
        engine, tok, _, config, _, _, stack = state
        plans = {}
        if args.calibration:
            evidence = json.loads(args.calibration.read_bytes())
            if evidence["device"] != config["device"]:
                raise ValueError("Calibration device")
            plans = decode25.verify(evidence)
        stack.callback(prefill24.release, engine)
        local = stack.enter_context(decode25.module(engine.gpu))
        stack.callback(prefill25.release, engine)
        backend = Session(engine, tok, local, plans, guard)
        stack.callback(backend.close)
        with open_local(backend, args.port) as http:
            http.timeout = 0.5
            print(f"X288 v2.5 is listening on 127.0.0.1:{http.server_port}", flush=True)
            while True:
                guard.poll()
                http.handle_request()
