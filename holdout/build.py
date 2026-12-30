"""Reproduce the fixed 32-step CPU greedy continuations from local files."""

import argparse
import hashlib
import json
import os
import platform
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

from tokenizers import Tokenizer

ROOT = Path(__file__).resolve().parent
ASSETS = {
    "config.json": "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd",
    "LICENSE": "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e",
    "tokenizer.json": "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    "model.safetensors": "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
}
FROZEN = {
    "prompts.json": "a4f32cc3ab31d14098999c65ee35848f5e65f3517fba7b30b2126003a6623e34",
    "inputs.json": "9e07932da45454a4132d95d99431f9a38c9b4755412b5f80f21ec2eb4de9325a",
}
STEPS = 32


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs(path):
    for folder, hashes in ((ROOT, FROZEN), (path, ASSETS)):
        for name, sha in hashes.items():
            if digest(folder / name) != sha:
                raise ValueError(f"SHA-256 mismatch for {name}")
    tok = Tokenizer.from_file(str(path / "tokenizer.json"))
    prompts = json.loads((ROOT / "prompts.json").read_bytes())
    frozen = json.loads((ROOT / "inputs.json").read_bytes())
    if len(prompts) != 12 or list(prompts) != list(frozen):
        raise ValueError("Invalid holdout case list")
    for name, text in prompts.items():
        ids = tok.encode(text, add_special_tokens=False).ids
        if (
            len(ids) != 256
            or tok.decode(ids, skip_special_tokens=False) != text
            or frozen[name] != {"prefix": ids}
        ):
            raise ValueError(f"Tokenization mismatch for {name}")
    return frozen


def generate(path, cases):
    import torch
    from transformers import Qwen3ForCausalLM

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    if torch.version.cuda is not None:
        raise RuntimeError("CPU-only PyTorch required")
    model, info = Qwen3ForCausalLM.from_pretrained(
        str(path.resolve()),
        dtype=torch.float32,
        local_files_only=True,
        use_safetensors=True,
        trust_remote_code=False,
        attn_implementation="eager",
        output_loading_info=True,
    )
    if any(info.values()) or model.config._attn_implementation != "eager":
        raise RuntimeError(f"Unexpected reference configuration {info}")
    model.eval()
    if any(p.device.type != "cpu" or p.dtype != torch.float32 for p in model.parameters()):
        raise RuntimeError("Reference must use FP32 CPU parameters")

    records = {}
    with torch.inference_mode():
        for name, case in cases.items():
            cache, generated = None, []
            prefix = case["prefix"]
            feed = prefix
            for step in range(STEPS):
                result = model(
                    input_ids=torch.tensor([feed], dtype=torch.long, device="cpu"),
                    past_key_values=cache,
                    use_cache=True,
                    logits_to_keep=1,
                )
                cache = result.past_key_values
                if cache.get_seq_length() != len(prefix) + step:
                    raise RuntimeError(f"Cache position mismatch at {name} row {step}")
                logits = result.logits
                if (
                    logits.shape != (1, 1, 151936)
                    or logits.dtype != torch.float32
                    or not torch.isfinite(logits).all()
                ):
                    raise RuntimeError("Unexpected output tensor")
                token = int(logits[0, 0].argmax().item())
                generated.append(token)
                feed = [token]  # The fixed horizon includes tokens following EOS.
            records[name] = dict(prefix=prefix, greedy=generated)
            print(f"{name} complete", flush=True)
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(ROOT):
        raise ValueError("Choose an output directory outside the release")
    cases = inputs(args.model_dir)
    records = generate(args.model_dir, cases)
    args.output.mkdir(exist_ok=True, parents=True)
    dest = args.output / "records.json"
    dest.write_bytes((json.dumps(records, separators=(",", ":")) + "\n").encode())
    summary = dict(
        repo="Qwen/Qwen3-0.6B",
        revision="c1899de289a04d12100db370d81485cdf75e47ca",
        checkpoint_sha256=ASSETS,
        frozen_sha256=FROZEN,
        records_sha256=digest(dest),
        platform=platform.system(),
        python=platform.python_version(),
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
        chat_template=False,
        cases=len(cases),
        prefix_length=256,
        steps=STEPS,
        stop_on_eos=False,
    )
    (args.output / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode())
    print(summary["records_sha256"])
    expected = ROOT / "records.json"
    if expected.exists() and json.loads(expected.read_bytes()) != records:
        raise SystemExit("Local greedy IDs differ from published records")


if __name__ == "__main__":
    main()
