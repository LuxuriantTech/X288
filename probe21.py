"""Run a deterministic loopback smoke test against an active 0.6B or 8B demo."""

import argparse
import json
from pathlib import Path
from urllib import request, error

CAPITAL = "What is the capital of Belgium? Reply with just the name of the city."
PENCILS = "A shelf has 6 boxes of 8 pencils. How many pencils are there?"
CASES = [
    (CAPITAL, 24, False),
    (PENCILS, 64, True),
    ("Count from one to ten.", 1, False),
    (PENCILS, 47, True),
    (PENCILS, 64, True),
    (CAPITAL, 24, False),
]


def check(data, size="0.6B"):
    if data["model"] != "x288-qwen3-" + size.lower() or len(data["calls"]) != len(CASES):
        raise ValueError(f"Expected the {size} demo")
    rows = data["calls"]
    for row, (text, limit, math) in zip(rows, CASES):
        if (row["prompt"], row["limit"], row["math"]) != (text, limit, math):
            raise ValueError("Unexpected request")
        if limit == 47:
            if row["status"] != 400:
                raise ValueError("Math budget validation")
            continue
        usage = row["usage"]
        if (
            row["status"] != 200
            or row["reason"] != ("length" if limit == 1 else "stop")
            or usage["prompt_tokens"] + usage["completion_tokens"] != usage["total_tokens"]
            or not 1 <= usage["completion_tokens"] <= limit
            or usage["prompt_tokens"] <= 0
        ):
            raise ValueError("Invalid response")
    if (
        rows[0] != rows[5]
        or rows[1] != rows[4]
        or "Brussels" not in rows[0]["text"]
        or rows[1]["text"] != "48"
    ):
        raise ValueError("Unexpected response after shape changes")
    return len(rows)


def run(port):
    origin = f"http://127.0.0.1:{port}/"
    opener = request.build_opener(request.ProxyHandler({}))

    def fetch(path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = request.Request(
            origin + path, data=data, headers={"Content-Type": "application/json"}
        )
        with opener.open(req, timeout=60) as res:
            return json.load(res)

    model = fetch("v1/models")["data"][0]["id"]
    calls = []
    for prompt, limit, math in CASES:
        row = dict(prompt=prompt, limit=limit, math=math)
        payload = dict(
            model=model,
            messages=[dict(role="user", content=prompt)],
            max_completion_tokens=limit,
            temperature=0,
        )
        if math:
            payload["x288_math"] = True
        try:
            obj = fetch("v1/chat/completions", payload)
            c = obj["choices"][0]
            row.update(
                status=200,
                text=c["message"]["content"],
                reason=c["finish_reason"],
                usage=obj["usage"],
            )
        except error.HTTPError as exc:
            with exc:
                if exc.code != 400 or limit != 47:
                    raise
                row.update(status=exc.code)
        calls.append(row)
    return dict(model=model, calls=calls)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--port", type=int, default=8288)
    p.add_argument("--size", choices=("0.6B", "8B"), default="0.6B")
    args = p.parse_args()
    evidence = run(args.port)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(check(evidence, args.size), "successful HTTP checks")
