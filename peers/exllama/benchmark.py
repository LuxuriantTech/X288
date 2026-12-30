"""Batch-one ExLlamaV3 baseline for X288. Requires the original Qwen3 checkpoint."""
import argparse
import collections
import hashlib
import json
import os
import platform
import statistics
import time
from importlib.metadata import version
from pathlib import Path

for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MAX_JOBS"):
    os.environ[name] = "1"
os.environ["HF_HUB_OFFLINE"] = "1"
import torch
from exllamav3 import Config, Model, Cache
from safetensors import safe_open


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, default=Path(__file__).resolve().parents[2] / "holdout/inputs.json")
    parser.add_argument("--out", type=Path, default=Path("exllama-rerun.json"))
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    data = json.loads(args.inputs.read_text(encoding="utf-8"))
    prompts = {k: torch.tensor([v["prefix"]], dtype=torch.long) for k,v in data.items()}
    assert len(prompts) == 12 and all(t.shape == (1, 256) for t in prompts.values())
    cfg = Config.from_directory(str(args.model.resolve()))
    model = Model.from_config(cfg)
    capacity = 512
    cache = Cache(model, max_num_tokens=capacity)
    model.load(device="cuda:0")
    assert model.modules[-1].quant_type == "fp16"

    def step(ids, past):
        logits = model.forward(ids, {"attn_mode": "flash_attn", "cache": cache,
                                     "batch_shape": (1, capacity), "past_len": past,
                                     "last_tokens_only": 1})
        return logits[:, -1, :].argmax(dim=-1, keepdim=True).cpu()

    def request(prompt):
        torch.cuda.synchronize()
        t0 = time.perf_counter_ns()
        generated = [step(prompt, 0)]
        torch.cuda.synchronize()
        t1 = time.perf_counter_ns()
        for i in range(31):
            generated.append(step(generated[-1], 256+i))
        ids = [t.item() for t in generated]
        torch.cuda.synchronize()
        t2 = time.perf_counter_ns()
        return dict(ids=ids, ttft_ms=(t1-t0)/1e6, decode_ms=(t2-t1)/1e6, total_ms=(t2-t0)/1e6)

    first = next(iter(prompts))
    warmup = request(prompts[first])
    print("Warmup", first, warmup, flush=True)
    trials = []
    for trial in range(3):
        rows = {k: request(t) for k,t in prompts.items()}
        trials.append(rows)
        print("Trial", trial+1, "ms", round(sum(r["total_ms"] for r in rows.values()), 3), flush=True)
    stable = all(t[k]["ids"] == trials[0][k]["ids"] for t in trials for k in prompts)
    flat = [r for t in trials for r in t.values()]
    summary = {k: statistics.median(r[k] for r in flat) for k in ("ttft_ms", "decode_ms", "total_ms")}
    summary["decode_tokens_s_pooled"] = 31000*len(flat)/sum(r["decode_ms"] for r in flat)
    summary["end_to_end_tokens_s_pooled"] = 32000*len(flat)/sum(r["total_ms"] for r in flat)
    summary["stable_ids"] = stable
    summary["warmup_matches"] = warmup["ids"] == trials[0][first]["ids"]
    meta = dict(gpu=torch.cuda.get_device_name(), cuda=torch.version.cuda,
                python=platform.python_version(), system=platform.system(),
                packages={p:version(p) for p in ("exllamav3","torch","triton-windows")},
                cache=cache.layer_type.__name__, cache_capacity=capacity,
                embedding_device=str(model.modules[0].device), head=model.modules[-1].quant_type,
                model=type(model).__name__, architecture=cfg.arch_string,
                peak_pytorch_allocated_bytes=torch.cuda.max_memory_allocated(),
                torch_threads=torch.get_num_threads(), inputs_sha256=sha(args.inputs))
    model.unload()
    with safe_open(str(args.model/"model.safetensors"), framework="np") as file:
        meta["source_dtypes"] = dict(collections.Counter(file.get_slice(k).get_dtype() for k in file.keys()))
    meta["sha256"] = {k:sha(args.model/k) for k in ("config.json", "model.safetensors", "tokenizer.json")}
    result = dict(metadata=meta, batch=1, prefix=256, generated=32, decode_steps=31,
                  warmup={first:warmup}, trials=trials, medians_and_pooled_rates=summary)
    args.out.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(meta, summary)


if __name__ == "__main__":
    main()
