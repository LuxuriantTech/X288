"""Same 16 label questions as in v1, unchanged. No answer is in the request metadata."""

from random import Random


def fixtures():
    random = Random(9192)
    fixtures = []
    for count in (12, 64):
        for j in range(8):
            ids = random.sample(range(100, 999), count)
            labels = list("ABCDEFGH") * (count // 8 + 1)
            random.shuffle(labels)
            where = round((count - 1) * j / 7)
            rows = "\n".join(f"Crate {n} is in section {lab}." for n, lab in zip(ids, labels))
            question = (
                "Read the storage list. Each crate has exactly one assigned section. "
                "Return the single uppercase letter of the section for the requested crate. "
                "Give only that letter without punctuation or explanation.\n\n"
                + rows
                + f"\n\nWhich section contains crate {ids[where]}? Answer with one letter."
            )
            fixtures.append(
                dict(records=count, index=where, question=question, expected=labels[where])
            )
    return fixtures


def run(path, precision, out):
    from device import GPU
    from model.profiles import load
    from shape import SIZE
    from engine import Engine
    from native import Libraries
    from generate import chat_ids, clipped
    from study import make_route
    from wide import Program
    from live import complete
    from scale import write
    from constrained import restricted, alphabet

    rows = fixtures()
    if SIZE == "8B" and precision != 4:
        raise ValueError("Use W4 for 8B on the test device")
    model = load(path)
    letters = alphabet(model.tokenizer, "ABCDEFGH")
    print("verified", SIZE, precision, flush=True)
    for row in rows:
        row["prefix"] = chat_ids(model.tokenizer, row["question"])
    with GPU() as gpu, Libraries(gpu) as lib:
        key = "w4kv6" if precision == 4 else "w12kv8"
        e = Engine(lib, model, 1024, (precision,), make_route(key, 193).kv, lanes=8)
        print("GPU bytes", e.allocated, flush=True)
        for n in sorted(set(len(row["prefix"]) for row in rows)):
            with Program(e, make_route(key, n), n, (2, 4, 8)) as graph:
                for row in rows:
                    if len(row["prefix"]) != n:
                        continue
                    for m in ("scalar", "live"):
                        row[m] = complete(graph, row["prefix"], 8, m)
                    if row["scalar"]["ids"] != row["live"]["ids"]:
                        raise ArithmeticError("Retrieval tokens diverged")
                    answer = model.tokenizer.decode(
                        clipped(row["live"]["ids"]), skip_special_tokens=False
                    ).strip()
                    row.update(output=answer, correct=answer == row["expected"])
                    picked = restricted(graph, row["prefix"], letters, 1)
                    row["restricted_ids"] = picked
                    row["restricted"] = model.tokenizer.decode(picked)
        data = dict(
            device=gpu.info["device"],
            revision=model.revision,
            size=SIZE,
            bits=precision,
            rows=rows,
            allocated=e.allocated,
        )
    write(out, data)
    print(SIZE, precision, sum(int(x["correct"]) for x in rows), "/", len(rows), flush=True)


if __name__ == "__main__":
    from pathlib import Path
    import argparse

    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--model-dir", type=Path, required=True)
    a.add_argument("--bits", type=int, choices=(12, 4), required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    run(p.model_dir, p.bits, p.out)
