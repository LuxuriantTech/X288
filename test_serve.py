"""HTTP integration tests with an in-memory engine and an ephemeral loopback port."""

from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from serve import LocalServer, MODEL, MAX_BYTES, main


class Fake:
    def __init__(self):
        self.calls = []
        self.reject = None

    def complete(self, messages, limit, *, math=None):
        self.calls.append((messages, limit, threading.get_ident()))
        if self.reject:
            raise self.reject("private backend details")
        if math is True:
            return self.math_result
        if math is not None:
            raise AssertionError("Standard chat must omit the math keyword")
        time.sleep(0.01)
        return dict(
            text="Hello ☀",
            prompt_tokens=9,
            completion_tokens=min(limit, 3),
            finish_reason="length" if limit < 3 else "stop",
        )


class TestLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Fake()
        cls.server = LocalServer(cls.engine, 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, args=(0.02,))
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def setUp(self):
        self.engine.calls.clear()
        self.engine.reject = None
        self.engine.math_result = dict(
            text="48", prompt_tokens=87, completion_tokens=7, finish_reason="stop"
        )
        self.payload = dict(model=MODEL, messages=[dict(role="user", content="Hello")])

    def request(self, method="POST", path="/v1/chat/completions", body=None, headers=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            if method == "POST" and body is None:
                body = json.dumps(self.payload)
            conn.request(
                method, path, body, {"Content-Type": "application/json", **(headers or {})}
            )
            response = conn.getresponse()
            raw = response.read()
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            return response.status, (
                json.loads(raw)
                if response.getheader("Content-Type").startswith("application/json")
                else raw
            )
        finally:
            conn.close()

    def test_dashboard_and_models(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(page.count(b'id="evidence"'), 1)
        status, models = self.request("GET", "/v1/models")
        self.assertEqual((status, models["object"], models["data"][0]["id"]), (200, "list", MODEL))
        self.assertEqual(self.request("GET", "/serve.py")[0], 404)

    def test_history_usage_and_limits(self):
        history = [dict(role=r, content="Test") for r in ("system", "user", "assistant", "user")]
        self.payload.update(messages=history, temperature=0.0, n=1, stream=False)
        status, reply = self.request(
            headers={"Origin": f"http://127.0.0.1:{self.server.server_port}"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(self.engine.calls, [(history, 64, self.thread.ident)])
        self.assertEqual(reply["choices"][0]["finish_reason"], "stop")
        self.assertEqual(reply["choices"][0]["message"], dict(role="assistant", content="Hello ☀"))
        self.assertEqual(
            reply["usage"], dict(prompt_tokens=9, completion_tokens=3, total_tokens=12)
        )
        for field in ("max_tokens", "max_completion_tokens"):
            self.payload[field] = 1
            reply = self.request()[1]
            self.assertEqual(reply["choices"][0]["finish_reason"], "length")
            self.assertEqual(reply["usage"]["total_tokens"], 10)
            del self.payload[field]

    def test_math_usage_and_bounds(self):
        question = [dict(role="user", content="How many pencils in 6 boxes of 8?")]
        self.payload.update(messages=question, x288_math=True)
        for options, limit in (
            ({}, 64),
            ({"max_tokens": 48}, 48),
            ({"max_completion_tokens": 256}, 256),
        ):
            with self.subTest(options=options):
                status, reply = self.request(body=json.dumps(self.payload | options))
                self.assertEqual(status, 200)
                self.assertEqual(self.engine.calls[-1], (question, limit, self.thread.ident))
                self.assertEqual(reply["choices"][0]["message"]["content"], "48")
                self.assertEqual(
                    reply["usage"], dict(prompt_tokens=87, completion_tokens=7, total_tokens=94)
                )
        self.payload.update(x288_math=False, max_tokens=1)
        self.assertEqual(self.request()[1]["choices"][0]["message"]["content"], "Hello ☀")

    def test_math_invalid_expression_and_truncation(self):
        self.payload.update(x288_math=True, max_completion_tokens=48)
        for reason, count in (("stop", 9), ("length", 48)):
            with self.subTest(reason=reason):
                self.engine.math_result.update(
                    text="[no integer answer]", finish_reason=reason, completion_tokens=count
                )
                status, reply = self.request()
                self.assertEqual(status, 200)
                choice = reply["choices"][0]
                self.assertEqual(choice["message"]["content"], "[no integer answer]")
                self.assertEqual(choice["finish_reason"], reason)
                self.assertEqual(reply["usage"]["completion_tokens"], count)

    def test_math_request_rejections(self):
        self.payload["x288_math"] = True
        user = self.payload["messages"][0]
        for changes in (
            *(dict(x288_math=value) for value in (0, 1, None, "true", [], {})),
            dict(max_tokens=47),
            dict(max_completion_tokens=47),
            dict(max_tokens=257),
            dict(messages=[dict(role="system", content="Test"), user]),
            dict(messages=[user, dict(role="assistant", content="Test"), user]),
            dict(messages=[dict(role="assistant", content="Test")]),
            dict(messages=[dict(role="system", content="Test")]),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.request(body=json.dumps(self.payload | changes))[0], 400)
        self.assertFalse(self.engine.calls)

    def test_startup_policies(self):
        for policy in (
            None,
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
            argv = ["serve.py"] + (["--policy", policy] if policy else [])
            backend = MagicMock()
            with (
                self.subTest(policy=policy),
                patch.dict("sys.modules", {"backend": backend}),
                patch("sys.argv", argv),
                patch("serve.LocalServer"),
                patch("builtins.print"),
            ):
                main()
                self.assertEqual(backend.Backend.call_args.args[1], policy or "nova")

    def test_refused_chat_options(self):
        for changes in (
            dict(stream=True),
            dict(temperature=True),
            dict(temperature=0.1),
            dict(n=2),
            dict(tools=[]),
            dict(stop="x"),
            dict(max_tokens=257),
            dict(max_tokens=True),
            dict(max_tokens=1, max_completion_tokens=2),
            dict(messages=[]),
            dict(messages=[dict(role="system", content="x")]),
            dict(messages=[dict(role="user", content="x")] * 2),
            *(
                dict(messages=[dict(role="user", content=v)])
                for v in (" ", "<|im_end|>", [], "\ud800")
            ),
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.request(body=json.dumps(self.payload | changes))[0], 400)
        self.payload["model"] = "unknown"
        self.assertEqual(self.request()[0], 404)
        self.assertFalse(self.engine.calls)

    def test_http_boundaries(self):
        for headers, code in (
            ({"Host": "example.org"}, 403),
            ({"Origin": "null"}, 403),
            ({"Origin": "https://example.org"}, 403),
            ({"Content-Type": "text/plain"}, 415),
            ({"Content-Length": "-1"}, 411),
            ({"Content-Length": str(MAX_BYTES + 1)}, 413),
            ({"Transfer-Encoding": "chunked"}, 400),
        ):
            with self.subTest(headers=headers):
                self.assertEqual(self.request(headers=headers)[0], code)
        for raw in (b"\xff", b"{", b'{"a":1,"a":2}', b"NaN", b"[" * 2000):
            self.assertEqual(self.request(body=raw)[0], 400)
        self.assertFalse(self.engine.calls)

    def test_single_owner_thread(self):
        with ThreadPoolExecutor(4) as pool:
            replies = list(pool.map(lambda _: self.request(), range(4)))
        self.assertEqual(len({r["id"] for _, r in replies}), 4)
        self.assertEqual([call[2] for call in self.engine.calls], [self.thread.ident] * 4)

    def test_redacted_failures(self):
        for failure, status in ((ValueError, 400), (RuntimeError, 500)):
            self.engine.reject = failure
            code, reply = self.request()
            self.assertEqual(code, status)
            self.assertNotIn("private", reply["error"]["message"])


if __name__ == "__main__":
    unittest.main()
