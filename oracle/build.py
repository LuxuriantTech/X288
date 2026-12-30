"""Rebuild local Qwen3 CPU logits and small, publishable reference records."""

import argparse
import hashlib
import json
import os
import platform
import re
from importlib.metadata import version
from pathlib import Path

for var in (
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "OMP_NUM_THREADS",
    "RAYON_NUM_THREADS",
    "HF_PARALLEL_LOADING_WORKERS",
):
    os.environ[var] = "1"
os.environ.update(
    CUDA_VISIBLE_DEVICES="-1",
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    HF_HUB_DISABLE_PROGRESS_BARS="1",
    TOKENIZERS_PARALLELISM="false",
)

import numpy as np
from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parent
REPO = "Qwen/Qwen3-0.6B"
REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"
ASSETS = {
    "config.json": "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd",
    "LICENSE": "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e",
    "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    "model.safetensors": "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
}
STEPS, VOCAB = 16, 151936


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def write(path, obj):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_bytes((json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n").encode())
    tmp.replace(path)


def prepare(model_dir, prompts):
    for name, sha in ASSETS.items():
        if digest(model_dir / name) != sha:
            raise ValueError(f"Checkpoint SHA-256 mismatch for {name}")
    tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    inputs = {}
    for name, text in prompts.items():
        if not re.fullmatch("[a-z][a-z0-9_]*", name):
            raise ValueError(f"Invalid record name {name}")
        ids = tokenizer.encode(text, add_special_tokens=False).ids
        prefix = ids[:-STEPS]
        if not 128 <= len(prefix) <= 1200 or tokenizer.decode(ids) != text:
            raise ValueError(f"Invalid prefix length or roundtrip for {name}: {len(prefix)}")
        inputs[name] = dict(prefix=prefix, targets=ids[-STEPS:])
    return inputs


def reference(model_dir, output, inputs):
    import torch
    from transformers import Qwen3ForCausalLM

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if torch.version.cuda is not None:
        raise RuntimeError("CPU-only PyTorch required")
    model, load_info = Qwen3ForCausalLM.from_pretrained(
        str(model_dir.resolve()),
        dtype=torch.float32,
        local_files_only=True,
        use_safetensors=True,
        trust_remote_code=False,
        attn_implementation="eager",
        output_loading_info=True,
    )
    if any(load_info.values()) or model.config._attn_implementation != "eager":
        raise RuntimeError(f"Unexpected reference configuration {load_info}")
    model.eval()
    if any(p.device.type != "cpu" or p.dtype != torch.float32 for p in model.parameters()):
        raise RuntimeError("Reference must use FP32 CPU parameters")

    records = {}
    with torch.inference_mode():
        for name, case in inputs.items():
            prefix, targets = case["prefix"], case["targets"]
            rows = np.empty((STEPS, VOCAB), dtype="<f4")
            cache = None
            for i in range(STEPS):
                feed = prefix if i == 0 else [targets[i - 1]]
                result = model(
                    input_ids=torch.tensor([feed], dtype=torch.long, device="cpu"),
                    past_key_values=cache,
                    use_cache=True,
                    logits_to_keep=1,
                )
                cache = result.past_key_values
                if cache.get_seq_length() != len(prefix) + i:
                    raise RuntimeError(f"Cache position mismatch at {name} row {i}")
                logits = result.logits
                if logits.shape != (1, 1, VOCAB) or logits.dtype != torch.float32:
                    raise RuntimeError("Unexpected output tensor")
                rows[i] = logits[0, 0].numpy()
            if not np.isfinite(rows).all():
                raise ValueError(f"Nonfinite logits at {name}")
            path = output / f"{name}.npy"
            tmp = path.with_suffix(".npy.tmp")
            with tmp.open("wb") as stream:
                np.save(stream, rows, allow_pickle=False)
            tmp.replace(path)
            records[name] = dict(
                **case, logits_sha256=digest(path), top1=rows.argmax(axis=1).tolist()
            )
            print(
                f"{name} prefix={len(prefix)} sha256={records[name]['logits_sha256']}", flush=True
            )
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Private output directory")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output == args.model_dir.resolve():
        raise ValueError("Choose a private destination outside the oracle source and checkpoint")
    output.mkdir(exist_ok=True, parents=True)
    src = ROOT / "prompts.json"
    inputs = prepare(args.model_dir, json.loads(src.read_bytes()))
    if len(inputs) != 12:
        raise ValueError("Expected 12 prompts")
    write(output / "ref.json", inputs)
    records = reference(args.model_dir, output, inputs)
    write(output / "records.json", records)
    summary = dict(
        repo=REPO,
        revision=REVISION,
        sha256=ASSETS,
        python=platform.python_version(),
        platform=platform.system(),
        packages={
            k: version(k)
            for k in (
                "torch",
                "transformers",
                "numpy",
                "tokenizers",
                "safetensors",
                "huggingface-hub",
            )
        },
        model="transformers.Qwen3ForCausalLM",
        device="cpu",
        threads=1,
        dtype="float32",
        attention="eager",
        input="raw text, no special tokens",
        logits_shape=[STEPS, VOCAB],
        cases=len(inputs),
        predictions=len(inputs) * STEPS,
        prefix_lengths={k: len(v["prefix"]) for k, v in inputs.items()},
        prompts_sha256=digest(src),
        ref_sha256=digest(output / "ref.json"),
        records_sha256=digest(output / "records.json"),
    )
    write(output / "summary.json", summary)


if __name__ == "__main__":
    main()
