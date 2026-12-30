"""Single-threaded local chat demo. Only main() imports the GPU backend."""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import time
import uuid

from shape import SIZE

MODEL = f"x288-qwen3-{SIZE.lower()}"
MAX_BYTES = 131072
DASHBOARD = Path(__file__).with_name("dashboard.html")


class Invalid(ValueError):
    def __init__(self, message, status=400, param=None):
        super().__init__(message)
        self.status = status
        self.param = param


def unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Invalid("Duplicate JSON key.")
    return result


def reject_constant(_):
    raise Invalid("Invalid JSON number.")


def validate(data):
    allowed = {
        "model",
        "messages",
        "max_tokens",
        "max_completion_tokens",
        "temperature",
        "stream",
        "n",
        "x288_math",
    }
    if not isinstance(data, dict) or data.keys() - allowed:
        raise Invalid("Expected an object with supported chat parameters only.")
    if data.get("model") != MODEL:
        raise Invalid(f"Use model {MODEL}.", 404, "model")
    if data.get("stream", False) is not False:
        raise Invalid("Streaming is unavailable.", param="stream")
    for field, value in (("temperature", 0), ("n", 1)):
        actual = data.get(field, value)
        if (
            type(actual) not in ((int, float) if field == "temperature" else (int,))
            or actual != value
        ):
            raise Invalid(f"Only {field}={value} is supported.", param=field)
    if "max_tokens" in data and "max_completion_tokens" in data:
        raise Invalid("Supply only one token limit.")
    math = data.get("x288_math", False)
    if type(math) is not bool:
        raise Invalid("x288_math must be a boolean.", param="x288_math")
    limit = data.get("max_completion_tokens", data.get("max_tokens", 64))
    minimum = 48 if math else 1
    if type(limit) is not int or not minimum <= limit <= 256:
        raise Invalid(f"Output limit must be an integer from {minimum} to 256.")
    messages = data.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 64:
        raise Invalid("Supply 1 to 64 messages.", param="messages")
    if math and len(messages) != 1:
        raise Invalid("x288_math requires a single user message.", param="messages")
    expected = "user"
    for index, message in enumerate(messages):
        if not isinstance(message, dict) or message.keys() != {"role", "content"}:
            raise Invalid("Each message needs exactly role and content.")
        content = message["content"]
        if (
            not isinstance(content, str)
            or not content.strip()
            or "<|" in content
            or "\0" in content
        ):
            raise Invalid("Use nonempty text without NUL or reserved <| markers.")
        content.encode("utf-8")
        if index == 0 and message["role"] == "system":
            continue
        if message["role"] != expected:
            raise Invalid("After an optional system message, alternate user and assistant.")
        expected = "assistant" if expected == "user" else "user"
    if expected != "assistant":
        raise Invalid("End with a user message.")
    return messages, limit, math


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def reply(self, status, body, mime="application/json"):
        if mime == "application/json":
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; "
            "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def guard(self):
        port = self.server.server_port
        suffix = "" if port == 80 else f":{port}"
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in ("localhost" + suffix, "127.0.0.1" + suffix):
            raise Invalid("Use the local server address.", 403)
        if self.headers.get_all("Origin", []) not in ([], ["http://" + hosts[0].lower()]):
            raise Invalid("Cross-origin requests are disabled.", 403)

    def read_chat(self):
        if "Transfer-Encoding" in self.headers or "Content-Encoding" in self.headers:
            raise Invalid("Use an uncompressed body with Content-Length.")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            raise Invalid("A single decimal Content-Length is required.", 411)
        if len(lengths[0]) > 8 or int(lengths[0]) > MAX_BYTES:
            raise Invalid(f"Body exceeds {MAX_BYTES} bytes.", 413)
        if len(self.headers.get_all("Content-Type", [])) != 1 or (
            self.headers.get_content_type() != "application/json"
            or self.headers.get_content_charset("utf-8") != "utf-8"
        ):
            raise Invalid("Use application/json with UTF-8.", 415)
        size = int(lengths[0])
        try:
            raw = self.rfile.read(size)
        except TimeoutError:
            raise Invalid("Body read timed out.", 408) from None
        if len(raw) != size:
            raise Invalid("Incomplete request.")
        try:
            return validate(
                json.loads(
                    raw.decode("utf-8"),
                    object_pairs_hook=unique_object,
                    parse_constant=reject_constant,
                )
            )
        except Invalid:
            raise
        except (ValueError, RecursionError):
            raise Invalid("Invalid UTF-8 JSON.") from None

    def dispatch(self):
        self.guard()
        if self.command == "GET" and self.path == "/":
            return self.reply(200, DASHBOARD.read_bytes(), "text/html")
        if self.command == "GET" and self.path == "/v1/models":
            return self.reply(
                200,
                {
                    "object": "list",
                    "data": [{"id": MODEL, "object": "model", "created": 0, "owned_by": "local"}],
                },
            )
        if self.command != "POST" or self.path != "/v1/chat/completions":
            raise Invalid("Unknown endpoint or method.", 404)
        messages, limit, math = self.read_chat()
        created = int(time.time())
        try:
            if math:
                result = self.server.engine.complete(messages, limit, math=True)
            else:
                result = self.server.engine.complete(messages, limit)
        except ValueError:
            raise Invalid(
                "Backend rejected the input. Check content and the 2048-token prompt limit."
            ) from None
        p, c = result["prompt_tokens"], result["completion_tokens"]
        reason = result["finish_reason"]
        if (
            type(p) is not int
            or p < 1
            or type(c) is not int
            or not 0 <= c <= limit
            or reason not in ("length", "stop")
            or (reason == "length" and c != limit)
            or not isinstance(result["text"], str)
        ):
            raise RuntimeError("Invalid backend result")
        self.reply(
            200,
            {
                "id": "chatcmpl-" + uuid.uuid4().hex,
                "object": "chat.completion",
                "model": MODEL,
                "created": created,
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": reason,
                        "logprobs": None,
                        "message": {"role": "assistant", "content": result["text"]},
                    }
                ],
                "usage": {"prompt_tokens": p, "completion_tokens": c, "total_tokens": p + c},
            },
        )

    def do_GET(self):
        try:
            self.dispatch()
        except Invalid as exc:
            self.reply(
                exc.status,
                {
                    "error": {
                        "message": str(exc),
                        "param": exc.param,
                        "type": "invalid_request_error",
                        "code": None,
                    }
                },
            )
        except Exception:
            self.reply(
                500,
                {
                    "error": {
                        "message": "Local inference failed.",
                        "param": None,
                        "type": "server_error",
                        "code": None,
                    }
                },
            )

    do_POST = do_GET


class LocalServer(HTTPServer):
    # One request at a time on the same thread that owns the CUDA context.
    def __init__(self, engine, port=8288):
        self.engine = engine
        super().__init__(("127.0.0.1", port), Handler)

    def handle_error(self, request, client_address):
        # A client may have disconnected during generation. Never log its request.
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path("model"))
    parser.add_argument("--port", type=int, default=8288)
    parser.add_argument(
        "--policy",
        choices=("nova", "draft", "vector", "prior", "width", "adaptive", "v1", "live", "scalar"),
        default="nova",
        help="Decoding policy (default: nova).",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    from backend import Backend

    with Backend(args.model_dir, args.policy) as engine, LocalServer(engine, args.port) as server:
        print(f"X288 at http://127.0.0.1:{server.server_port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
