"""Single-GPU Qwen3 inference probe. Only main() needs third-party packages."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import statistics
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Hub revision, distinct parameters, shard count, manifest digest.
MODELS = {
    "0.6B": ("c1899de289a04d12100db370d81485cdf75e47ca", 596049920, 1,
             "669c3bd9c06e40103a1b36c0f4248431d7c011cea36c12b33765702eb8764df1"),
    "1.7B": ("70d244cc86ccca08cf5af4e1e306ecf908b1ad5e", 1720574976, 2,
             "43704688edeb53393b6669a9958dd983c6c5fdf615723a3317a20fba4241693d"),
    "4B": ("1cfa9a7208912126459214e8b04321603b3df60c", 4022468096, 3,
           "1410f5a22091a2354a17dc3922835dddd010c0f7285193a650db600a88c0c085"),
    "8B": ("b968826d9c46dd6066d109eabc6255188de91218", 8190735360, 5,
           "10d4fc22a240ce2d709761cc33ccccb2c022306c020419c171adf2657dbada58"),
    "14B": ("40c069824f4251a91eefaf281ebe4c544efd3e18", 14768307200, 8,
            "70a6e923dfaebbf01ff01540e57be8ead9e64c601e2ecfb5cdeea41bb059db46"),
    "32B": ("9216db5781bf21249d130ec9da846c4624c16137", 32762123264, 17,
            "6bdac87d942cd10256692f13d7161dbe8904de241086e2df948ec581486b30d6"),
}
SYSTEM = "Give only the requested answer. No explanation, quotes or markdown."
LIMIT = 40
EOS = (151645, 151643)
REPEATS = 3
ROOT = Path(__file__).resolve().parent


def cases():
    rows = [f"Bin {i:03d} holds batch {(i * 3719 + 2041) % 10000:04d}."
            for i in range(160)]
    return [
        ("sum", "What is 37 + 58? Answer with digits only.", "95"),
        ("order", "Sort these integers in ascending order. Separate them with commas "
         "and no spaces: 48,13,91,36,72,25,84,67,59,12", "12,13,25,36,48,59,67,72,84,91"),
        ("rule", "Every blue box has a lid. Box K is blue. Does box K have a lid? "
         "Answer with exactly yes or no.", "yes"),
        ("retrieval", "Warehouse records:\n" + "\n".join(rows) +
         "\nWhich four-digit batch is in bin 073? Give just the four digits.",
         rows[73][-5:-1]),
    ]


def files(n):
    names = ["config.json", "generation_config.json", "merges.txt", "vocab.json",
             "tokenizer.json", "tokenizer_config.json"]
    if n == 1:
        return names + ["model.safetensors"]
    return names + ["model.safetensors.index.json"] + [
        f"model-{i:05d}-of-{n:05d}.safetensors" for i in range(1, n + 1)]


def fingerprint(path):
    if path.name == "tokenizer.json" or path.suffix == ".safetensors":
        h = hashlib.sha256()
    else:
        h = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(4 << 20), b""):
            h.update(chunk)
    return path.name + " " + h.hexdigest()


def prepare(size, snapshot, folder):
    rev, _, n, expected = MODELS[size]
    repo = "Qwen/Qwen3-" + size

    def stage(name):
        target = folder / name
        if snapshot:
            target.symlink_to((snapshot / name).resolve(strict=True))
        else:
            from huggingface_hub import hf_hub_download, constants
            try:
                cached = hf_hub_download(repo, name, revision=rev, token=False)
            except Exception as exc:
                if constants.HF_HUB_OFFLINE or isinstance(exc, (PermissionError, FileExistsError)):
                    raise
                print(f"{name}: {type(exc).__name__}, retrying anonymous HTTPS", flush=True)
                url = f"https://huggingface.co/{repo}/resolve/{rev}/{name}?download=true"
                with urllib.request.urlopen(url, timeout=90) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 4 << 20)
            else:
                target.symlink_to(Path(cached).resolve(strict=True))
        return fingerprint(target)

    with ThreadPoolExecutor(4) as pool:
        inventory = "\n".join(sorted(pool.map(stage, files(n))))
    if hashlib.sha256(inventory.encode()).hexdigest() != expected:
        raise ValueError(f"{repo}: snapshot mismatch at {rev}")


def encode(tokenizer, prompt):
    chat = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    rendered = tokenizer.apply_chat_template(chat, tokenize=False, add_generation_prompt=True,
                                             enable_thinking=False)
    if not rendered.endswith("<think>\n\n</think>\n\n"):
        raise ValueError("Unexpected thinking mode or template")
    return tokenizer(rendered, add_special_tokens=False, return_tensors="pt").input_ids.cuda()


def generate(torch, model, ids, limit):
    generated = []
    cache = None
    torch.cuda.synchronize()
    start = time.perf_counter_ns()
    for i in range(limit):
        result = model(input_ids=ids, past_key_values=cache, use_cache=True, logits_to_keep=1)
        cache = result.past_key_values
        if cache is None:
            raise RuntimeError("KV cache disabled")
        ids = result.logits[:, -1, :].argmax(dim=-1, keepdim=True)
        token = ids.item()  # Blocking host read, includes each greedy decision.
        now = time.perf_counter_ns()
        if i == 0:
            first = now
        generated.append(token)
        if token in EOS:
            break
    return generated, [first - start, now - first]


def measure(torch, tokenizer, model, case):
    key, prompt, expected = case
    ids = encode(tokenizer, prompt)
    generate(torch, model, ids, 4)
    torch.cuda.reset_peak_memory_stats()
    samples = [generate(torch, model, ids, LIMIT) for _ in range(REPEATS)]
    tokens = samples[0][0]
    if any(other != tokens for other, _ in samples):
        raise RuntimeError(f"{key}: inconsistent greedy tokens across repetitions")
    stop = tokens[-1] in EOS
    output = tokenizer.decode(tokens[:-1] if stop else tokens, skip_special_tokens=False,
                              clean_up_tokenization_spaces=False)
    return dict(case=key, expected=expected, input_tokens=ids.shape[1], output=output,
                tokens=tokens, exact=stop and output.strip() == expected,
                ns=[pair for _, pair in samples], peak_bytes=torch.cuda.max_memory_allocated())


def summarize(rows):
    steps = sum((len(r["tokens"]) - 1) * len(r["ns"]) for r in rows)
    decode = sum(pair[1] for r in rows for pair in r["ns"])
    return dict(correct=sum(r["exact"] for r in rows), cases=len(rows),
                median_ttft_ms=round(statistics.median(t for r in rows for t, _ in r["ns"]) / 1e6, 4),
                decode_tokens_per_s=round(steps * 1e9 / decode, 4) if steps else None,
                peak_bytes=max(r["peak_bytes"] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gpu", action="store_true", required=True)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--snapshot", type=Path, help="Local copy of the exact pinned files")
    args = parser.parse_args()
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "90")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    import torch
    if not torch.cuda.is_available() or torch.cuda.get_device_capability()[0] < 8:
        parser.error("A CUDA GPU with native BF16 support is required")
    import transformers
    import safetensors
    from transformers import AutoTokenizer, AutoModelForCausalLM
    device = torch.cuda.get_device_properties(0)
    rev, count, _, digest = MODELS[args.model]
    repo = "Qwen/Qwen3-" + args.model
    print(f"{device.name}: verifying {repo} at {rev}", flush=True)
    with tempfile.TemporaryDirectory() as tmp, torch.inference_mode():
        prepare(args.model, args.snapshot, Path(tmp))
        options = dict(trust_remote_code=False, token=False, local_files_only=True)
        tokenizer = AutoTokenizer.from_pretrained(tmp, **options)
        kw = "dtype" if int(transformers.__version__.split(".")[0]) >= 5 else "torch_dtype"
        model = AutoModelForCausalLM.from_pretrained(
            tmp, use_safetensors=True, attn_implementation="sdpa",
            **options, **{kw: torch.bfloat16}).eval().cuda()
        params = sum(p.numel() for p in model.parameters())
        if params != count or any(not p.is_cuda or p.dtype != torch.bfloat16 for p in model.parameters()):
            raise ValueError(f"Unexpected model placement, dtype or parameter count ({params})")
        print(f"Loaded {params:,} distinct BF16 parameters", flush=True)
        rows = [measure(torch, tokenizer, model, case) for case in cases()]
    result = dict(schema="qwen3-cuda-v1", model=repo, revision=rev, manifest=digest,
                  parameters=params, gpu=device.name, gpu_bytes=device.total_memory,
                  python=platform.python_version(), torch=str(torch.__version__),
                  cuda=torch.version.cuda, transformers=transformers.__version__,
                  safetensors=safetensors.__version__, dtype="bf16", attention="sdpa",
                  batch=1, repeats=REPEATS, limit=LIMIT, rows=rows, summary=summarize(rows))
    data = (json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            + "\n").encode()
    if len(data) >= 10000:
        raise ValueError("Evidence exceeds the size limit")
    dest = ROOT / f"qwen3-{args.model}.json"
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(dest)
    print(dest.name, len(data), result["summary"], flush=True)


if __name__ == "__main__":
    main()
