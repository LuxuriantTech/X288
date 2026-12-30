"""Exercise the local 0.6B service using the entire arithmetic set and a fixed 48-ID cap."""

import argparse
import json
from pathlib import Path
from urllib import request

from holdout22 import cases
from coach22 import answer
from audit import valid, read


def run(port):
    origin = f"http://127.0.0.1:{port}/v1/"
    opener = request.build_opener(request.ProxyHandler({}))
    with opener.open(origin + "models", timeout=30) as resp:
        model = json.load(resp)["data"][0]["id"]
    valid(model == "x288-qwen3-0.6b", "Unexpected served model")
    rows = {}
    for q in cases():
        if q["category"] != "Math":
            continue
        payload = dict(
            model=model,
            messages=[dict(role="user", content=q["prompt"])],
            temperature=0,
            max_completion_tokens=48,
            x288_math=True,
        )
        req = request.Request(
            origin + "chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=60) as resp:
            body = json.load(resp)
            choice = body["choices"][0]
            rows[q["id"]] = dict(
                text=choice["message"]["content"],
                reason=choice["finish_reason"],
                usage=body["usage"],
            )
    return dict(model=model, rows=rows)


def check(record):
    data = read("results/arith22-0.6B.json")["rows"]
    valid(
        record["model"] == "x288-qwen3-0.6b" and set(record["rows"]) == set(data), "HTTP coverage"
    )
    same = 0
    exact = 0
    for q in cases():
        if q["category"] != "Math":
            continue
        item = record["rows"][q["id"]]
        sample = data[q["id"]]["assisted"]
        expected = answer(sample["text"]) if sample["eos"] else None
        usage = item["usage"]
        valid(
            item["reason"] in ("stop", "length")
            and type(item["text"]) is str
            and usage["prompt_tokens"] == len(sample["prefix"])
            and 1 <= usage["completion_tokens"] <= 48
            and usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"],
            "HTTP usage",
        )
        same += int(
            item["text"] == (expected if expected is not None else "[no integer answer]")
            and usage["completion_tokens"] == len(sample["ids"])
            and item["reason"] == ("stop" if sample["eos"] else "length")
        )
        exact += int(item["text"] == q["expected"])
    return dict(total=len(data), matches=same, correct=exact)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--port", type=int, default=8288)
    args = p.parse_args()
    evidence = run(args.port)
    args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(check(evidence))
