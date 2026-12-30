"""Fixed-length batch-one generation. Text rendering stops at the first chat end marker."""

import argparse
from dataclasses import replace
import json
from pathlib import Path
import time
from engine import Engine, require
from model.profiles import load
from native import Libraries
from device import GPU
from study import make_route, SPECS


def chat_ids(tokenizer, prompt):
    text = (
        "<|im_start|>user\n" + prompt + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )
    return tokenizer.encode(text, add_special_tokens=False).ids


def clipped(ids):
    return ids[: next((j for j, t in enumerate(ids) if t in (151643, 151645)), len(ids))]


def single(model, prompt, method, count, raw=False):
    tokens = (
        model.tokenizer.encode(prompt, add_special_tokens=False).ids
        if raw
        else chat_ids(model.tokenizer, prompt)
    )
    n = len(tokens)
    require(
        0 < n <= 16384 and 1 <= count <= 512, "Use 1..16384 prefix tokens and 1..512 new tokens"
    )
    wide = method in ("v1", "v2", "w4reuse", "w4adaptive")
    r = make_route(
        {"v1": "w12kv8", "v2": "w12kv8", "w4reuse": "w4kv6", "w4adaptive": "w4kv6"}.get(
            method, method
        ),
        n,
    )
    if r.kv != "cudnn" and n < r.splits:
        require(
            n >= 4,
            "A local split needs at least four tokens. Use the dense path for shorter prefixes.",
        )
        r = replace(r, splits=4)
    if r.kv in ("k8v6", "k8v8"):
        require(
            n >= 128, "K8 gains use the first 128 tokens. Use w12 or dense for a shorter prefix."
        )
    cap = max(128, ((n + count + (6 if wide else 0) + 15) // 16) * 16)
    storage = r.kv if r.kv != "cudnn" else "fp16"
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, cap, (r.packed,), storage, lanes=8 if wide else 1)
        if wide:
            from wide import Program

            with Program(e, r, n, (2, 4, 8)) as op:
                result = op.execute(
                    [tokens], count, "adaptive" if method in ("v2", "w4adaptive") else "auto"
                )
                ids = result["ids"][0]
                answer = clipped(ids)
                return dict(
                    method=method,
                    prefix_tokens=n,
                    requested=count,
                    visible_ids=answer,
                    text=model.tokenizer.decode(answer, skip_special_tokens=True),
                    ids=ids,
                    warm_request_ms=result["wall_us"] / 1000,
                    decode_us=result["decode_us"],
                    trace=result["trace"],
                    device=gpu.info["device"],
                    weights_bytes=e.weights[r.packed].nbytes,
                    kv_capacity_bytes=r.cache_bytes(cap),
                    explicit_allocations_bytes=e.allocated,
                )
        with e.prepare(r, tokens) as request:
            start = time.perf_counter_ns()
            ids = request.generate(tokens, count)
            elapsed = (time.perf_counter_ns() - start) / 1e6
            answer = clipped(ids)
            return dict(
                method=method,
                prefix_tokens=n,
                requested=count,
                visible_ids=answer,
                text=model.tokenizer.decode(answer, skip_special_tokens=True),
                ids=ids,
                warm_request_ms=elapsed,
                device=gpu.info["device"],
                weights_bytes=e.weights[r.packed].nbytes,
                kv_capacity_bytes=r.cache_bytes(cap),
                explicit_allocations_bytes=e.allocated,
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--tokens", type=int, default=64)
    parser.add_argument(
        "--route", choices=("v1", "v2", "w4reuse", "w4adaptive") + tuple(SPECS), default="v2"
    )
    parser.add_argument("--raw", action="store_true", help="Pass raw text without the chat format")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = single(load(args.model_dir), args.prompt, args.route, args.tokens, args.raw)
    print(result["text"])
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
        )


if __name__ == "__main__":
    main()
