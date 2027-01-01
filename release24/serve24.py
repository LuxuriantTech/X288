"""Local chat API for the optimized Qwen3-8B path. No document cache crosses requests."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib import request

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import prefill24
import probe21


def backend_type():
    from backend import Backend
    from shape import SIZE

    if SIZE != "8B":
        raise ValueError("Set X288_SIZE=8B for this entry point")

    class PrefillBackend(Backend):
        def __init__(self, model_dir, tail=True):
            super().__init__(model_dir, "nova")
            self.tail = tail

        def __enter__(self):
            super().__enter__()
            self.stack.callback(prefill24.release, self.engine)
            return self

        def complete(self, messages, max_tokens, *, math=False):
            if self.engine is None:
                raise RuntimeError("Inactive v2.4 backend")
            with prefill24.install(self.engine, tail=self.tail):
                return super().complete(messages, max_tokens, math=math)

    return PrefillBackend


def examples(raw):
    for n in (128, 512, 1024, 2048):
        yield next(row for row in raw["cases"] if row["target"] == n)


def smoke(engine, tokenizer, bank, raw, monitor):
    """Reuse the resident engine and create fresh graph shapes through the real HTTP handler."""
    from generate import clipped
    from serve import LocalServer, MODEL

    backend = backend_type()(None, raw["optimizer"]["tail_enabled"])
    backend.engine = engine
    backend.tok = tokenizer
    backend.bank = bank
    backend.revision = raw["revision"]
    try:
        with LocalServer(backend, 0) as server, ThreadPoolExecutor(max_workers=1) as pool:

            def client():
                try:
                    original = probe21.run(server.server_port)
                    probe21.check(original, "8B")
                    replies = []
                    opener = request.build_opener(request.ProxyHandler({}))
                    for row in examples(raw):
                        monitor.poll()
                        payload = dict(
                            model=MODEL,
                            max_tokens=48,
                            temperature=0,
                            messages=[dict(role="user", content=row["prompt"])],
                        )
                        url = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
                        req = request.Request(
                            url,
                            data=json.dumps(payload).encode(),
                            headers={"Content-Type": "application/json"},
                        )
                        with opener.open(req, timeout=90) as response:
                            data = json.load(response)
                        choice = data["choices"][0]
                        replies.append(
                            dict(
                                id=row["id"],
                                usage=data["usage"],
                                text=choice["message"]["content"],
                                finish=choice["finish_reason"],
                            )
                        )
                    return dict(original=original, replies=replies)
                finally:
                    server.shutdown()

            results = pool.submit(client)
            server.serve_forever(poll_interval=0.1)
            evidence = results.result()
        for row in evidence["replies"]:
            ids = raw["scalar"][row["id"]]["ids"]
            expected = tokenizer.decode(clipped(ids), skip_special_tokens=True)
            if row["text"] != expected:
                raise ValueError("API and scalar text diverged")
            row["scalar_sha256"] = sha256(expected.encode("utf-8")).hexdigest()
        verify(evidence, raw)
        return evidence
    finally:
        # The outer campaign owns the engine, library, bank and CUDA module.
        backend.__exit__(None, None, None)


def verify(evidence, raw):
    verified = probe21.check(evidence["original"], "8B")
    for row, case in zip(evidence["replies"], examples(raw), strict=True):
        ids = raw["scalar"][case["id"]]["ids"]
        n = case["target"]
        usage = dict(prompt_tokens=n, completion_tokens=len(ids), total_tokens=n + len(ids))
        reason = "stop" if ids[-1] in (151643, 151645) else "length"
        if (
            row["id"] != case["id"]
            or row["usage"] != usage
            or row["finish"] != reason
            or (sha256(row["text"].encode("utf-8")).hexdigest() != row["scalar_sha256"])
        ):
            raise ValueError("Incorrect long input API result")
        verified += 1
    return verified


if __name__ == "__main__":
    import serve

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--port", type=int, default=8288)
    p.add_argument("--no-tail", action="store_true", help="Disable the last-layer shortcut")
    args = p.parse_args()
    if not 1 <= args.port <= 65535:
        p.error("Invalid port")
    serve.DASHBOARD = HERE / "dashboard.html"
    with (
        backend_type()(args.model_dir, not args.no_tail) as engine,
        serve.LocalServer(engine, args.port) as http,
    ):
        print(f"X288 v2.4 at http://127.0.0.1:{http.server_port}/", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
