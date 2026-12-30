"""Generate three matched math reply sets without scoring or requesting answer keys."""

import argparse
from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path

import challenges
import math_mode


MODES = ("plain", "examples", "assisted")
LIMIT = 48
CAPACITY = 512


def prompts(demo):
    questions = [(q["id"], q["prompt"]) for q in challenges.cases() if q["category"] == "Math"]
    if len(questions) != 64 or len({key for key, _ in questions}) != 64:
        raise ValueError("Expected 64 distinct math cases")
    examples = [dict(role=role, content=text) for role, text in demo]
    for key, question in questions:
        user = [dict(role="user", content=question)]
        yield key, "plain", user
        yield key, "examples", examples + user
        yield key, "assisted", math_mode.messages(question)


def prompt_hash(chats):
    return sha256(json.dumps(chats, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def totals(rows):
    result = {}
    for mode in MODES:
        samples = [row[mode] for row in rows.values()]
        result[mode] = dict(
            requests=len(samples),
            input_ids=sum(len(s["prefix"]) for s in samples),
            output_ids=sum(len(s["ids"]) for s in samples),
            no_eos=sum(not s["eos"] for s in samples),
            **{
                field: round(sum(s[field] for s in samples), 3)
                for field in ("prefill_us", "decode_us", "wall_us")
            },
        )
    return result


def run(root, out):
    from backend import encode_chat
    from device import GPU
    from engine import Engine
    from generate import clipped
    from instruction import DEMO
    from live import complete, EOS
    from model.profiles import load
    from native import Libraries
    from scale import write
    from shape import SIZE
    from study import make_route
    import wide

    if SIZE not in ("0.6B", "1.7B", "4B"):
        raise ValueError("Use a supported W12 model")
    chats = list(prompts(DEMO))
    model = load(root)
    groups = defaultdict(list)
    for key, name, chat in chats:
        prefix = encode_chat(model.tokenizer, chat)
        if not 4 <= len(prefix) <= CAPACITY - LIMIT - 6:
            raise ValueError(f"Chat outside capacity for {key} {name}")
        groups[len(prefix)].append((key, name, prefix))
    rows = defaultdict(dict)
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, CAPACITY, (12,), "k16v8", lanes=8)
        print(SIZE, e.allocated, len(groups), "prefix lengths", flush=True)
        with wide.DecodeBank(e) as bank:
            for n, batch in sorted(groups.items()):
                route = make_route("w12kv8", n)
                if n < route.splits:
                    route = replace(route, splits=4)
                with wide.Program(e, route, n, (2, 4, 8), bank=bank) as graph:
                    for key, name, prefix in batch:
                        sample = complete(graph, prefix, LIMIT, "adaptive")
                        ids = sample["ids"]
                        rows[key][name] = dict(
                            prefix=prefix,
                            ids=ids,
                            eos=ids[-1] in EOS,
                            text=model.tokenizer.decode(clipped(ids), skip_special_tokens=True),
                            **{
                                k: sample[k]
                                for k in ("prefill_us", "decode_us", "wall_us", "trace")
                            },
                        )
                e.prefills.pop(n, None)
        raw = dict(
            model=SIZE,
            revision=model.revision,
            device=gpu.info["device"],
            bits=12,
            capacity=CAPACITY,
            limit=LIMIT,
            method="adaptive",
            prompts_sha256=prompt_hash(chats),
            rows=rows,
            totals=totals(rows),
        )
    write(out, raw)
    print(SIZE, raw["totals"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.model_dir, args.out)
