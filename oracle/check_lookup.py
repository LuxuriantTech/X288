"""Independent, greedy FP32 rerun of the lookup test in results/lookup.json."""

import argparse
import json
from pathlib import Path
from build import ROOT, REVISION, ASSETS, digest, write
from tokenizers import Tokenizer
import torch
from transformers import Qwen3ForCausalLM


def evaluate(model_dir):
    dataset = ROOT.parent / "results" / "lookup.json"
    cases = json.loads(dataset.read_bytes())
    if cases["revision"] != REVISION or any(digest(model_dir / k) != v for k, v in ASSETS.items()):
        raise ValueError("Unexpected checkpoint")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if torch.version.cuda is not None:
        raise RuntimeError("CPU-only PyTorch required")
    model, info = Qwen3ForCausalLM.from_pretrained(
        str(model_dir.resolve()),
        dtype=torch.float32,
        local_files_only=True,
        use_safetensors=True,
        trust_remote_code=False,
        attn_implementation="eager",
        output_loading_info=True,
    )
    model.eval()
    if any(info.values()) or any(
        p.dtype != torch.float32 or p.device.type != "cpu" for p in model.parameters()
    ):
        raise ValueError("Unexpected parameters")
    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    records = []
    with torch.inference_mode():
        for trial, row in enumerate(cases["cases"]):
            sequence = (
                "<|im_start|>user\n"
                + row["question"]
                + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
            )
            batch = tokenizer.encode(sequence, add_special_tokens=False).ids
            if batch != row["ids"]:
                raise ValueError("Tokenization mismatch")
            cache = None
            ids = []
            for _ in range(8):
                out = model(
                    input_ids=torch.tensor([batch], dtype=torch.long),
                    past_key_values=cache,
                    use_cache=True,
                    logits_to_keep=1,
                )
                cache = out.past_key_values
                batch = [int(out.logits[0, 0].argmax().item())]
                ids.extend(batch)
            stop = next((i for i, t in enumerate(ids) if t in (151643, 151645)), 8)
            answer = tokenizer.decode(ids[:stop], skip_special_tokens=False).strip()
            records.append(
                dict(index=trial, ids=ids, output=answer, correct=answer == row["expected"])
            )
            print(trial, repr(answer), row["expected"], flush=True)
    return dict(revision=REVISION, lookup_sha256=digest(dataset), cases=records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    write(a.out, evaluate(a.model_dir))
