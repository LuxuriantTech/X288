"""Frozen, paired Qwen3 input-length study. No model initialization."""

from hashlib import sha256
import json
from pathlib import Path

TARGETS = (128, 512, 1024, 2048)
CORPUS = Path(__file__).with_name("corpus.json")
CORPUS_SHA256 = "b29b90100bec5fda7648cb70c9b2cb62df240be882886d141dbb7ffa28c825bc"


def load_corpus():
    data = CORPUS.read_bytes()
    if sha256(data).hexdigest() != CORPUS_SHA256:
        raise ValueError("Frozen context corpus digest mismatch")
    return json.loads(data)


def prompts():
    for item in load_corpus():
        family = item["family"]
        for target, cut in zip(TARGETS, item["cuts"], strict=True):
            prompt = "\n".join([item["anchor"], *item["records"][:cut], "", item["task"]])
            yield dict(
                id=f"{family}-{target}",
                family=family,
                category=item["category"],
                target=target,
                prompt=prompt,
            )


def build(tokenizer):
    """Call the production formatter lazily so plain corpus inspection needs only Python."""
    from generate import chat_ids

    rows = []
    for row in prompts():
        ids = chat_ids(tokenizer, row["prompt"])
        if len(ids) != row["target"]:
            raise ValueError(f"{row['id']} formatted to {len(ids)} tokens")
        rows.append(dict(row, prefix=list(ids)))
    return rows
