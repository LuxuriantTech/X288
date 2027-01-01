# SPDX-License-Identifier: Apache-2.0
"""Paired, end-to-end Optdigits training on a PyTorch host."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import time
import urllib.request

HERE = Path(__file__).resolve().parent
REV = "c14481c5f31ceb00f72b48eec311e468950a755f"
URL = f"https://raw.githubusercontent.com/LuxuriantTech/X288/{REV}/hardware/m12-r5/inference/"
FILES = {
    "optdigits.tra": (3823, "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd"),
    "optdigits.tes": (1797, "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8"),
}
SEEDS = (288, 1206)
WIDTHS = (128, 2048)
BATCH, EPOCHS = 256, 20
LR, DECAY = 0.001, 0.01


def load(name, directory):
    if directory is not None:
        raw = (directory / name).read_bytes()
    else:
        for retry in range(3):
            try:
                with urllib.request.urlopen(URL + name, timeout=20) as stream:
                    raw = stream.read(600000)
                break
            except OSError:
                if retry == 2:
                    raise
                time.sleep(1 + retry)
    n, digest = FILES[name]
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"{name}: wrong SHA-256, use the unmodified R5 bytes")
    rows = [list(map(int, line.split(b","))) for line in raw.splitlines()]
    if len(rows) != n or any(len(r) != 65 or min(r) < 0 or max(r[:64]) > 16 or r[64] > 9 for r in rows):
        raise ValueError(f"{name}: invalid split")
    return rows


def datasets(directory, device):
    def split(name):
        data = torch.tensor(load(name, directory), dtype=torch.long)
        return data[:, :64].float(), data[:, 64].contiguous()
    x, y = split("optdigits.tra")
    mean = x.mean(dim=0)
    scale = x.std(dim=0, unbiased=False).clamp_min(1.0)
    xt, yt = split("optdigits.tes")
    return tuple(t.to(device) for t in ((x - mean) / scale, y, (xt - mean) / scale, yt))


def fit(data, width, seed, precision, epochs):
    x, y, xt, yt = data
    gpu = x.is_cuda
    amp = precision == "bf16"
    nn = torch.nn
    torch.manual_seed(seed)
    model = nn.Sequential(nn.Linear(64, width), nn.GELU(), nn.Linear(width, width),
                          nn.GELU(), nn.Linear(width, 10)).to(x.device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=DECAY, fused=gpu)
    gen = torch.Generator().manual_seed(seed + 10000)
    order = torch.stack([torch.randperm(len(x), generator=gen) for _ in range(epochs)]).to(x.device)
    initial = [p.detach().cpu().clone() for p in model.parameters()]
    count = sum(p.numel() for p in model.parameters() if p.requires_grad)

    @torch.no_grad()
    def score(features, labels):
        logits = model(features)
        correct = (logits.argmax(dim=1) == labels).sum().item()
        return dict(loss=round(nn.functional.cross_entropy(logits, labels).item(), 8),
                    correct=correct, accuracy=round(correct / len(labels), 8))

    before = score(x, y)
    if gpu:
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start, stop = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
        start.record()
    wall = time.perf_counter()
    steps = 0
    for epoch in order.unbind():
        for idx in epoch.split(BATCH):
            opt.zero_grad(set_to_none=True)
            with torch.autocast(x.device.type, dtype=torch.bfloat16, enabled=amp):
                logits = model(x.index_select(0, idx))
                loss = nn.functional.cross_entropy(logits, y.index_select(0, idx))
            loss.backward()
            opt.step()
            steps += 1
    if gpu:
        stop.record()
        torch.cuda.synchronize()
    seconds = time.perf_counter() - wall
    timing = dict(wall_s=round(seconds, 6))
    if gpu:
        timing.update(cuda_ms=round(start.elapsed_time(stop), 4),
                      peak_allocated_bytes=torch.cuda.max_memory_allocated())
    if seed == 0:  # warm-up never evaluates held-out examples
        return
    deltas = [round((p.detach().cpu() - q).abs().max().item(), 9)
              for p, q in zip(model.parameters(), initial)]
    if not all(d > 0 for d in deltas):
        raise RuntimeError("At least one parameter tensor did not change")
    model.eval()
    return dict(width=width, seed=seed, precision=precision, parameters=count, steps=steps,
                before=before, train=score(x, y), test=score(xt, yt),
                max_abs_updates=deltas, **timing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--gpu", action="store_true")
    mode.add_argument("--smoke", action="store_true", help="CPU only, no results file")
    parser.add_argument("--data-dir", type=Path, help="directory with both pinned Optdigits files")
    args = parser.parse_args()
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    global torch
    import torch
    device = "cuda" if args.gpu else "cpu"
    if args.gpu:
        if not torch.cuda.is_available() or torch.version.cuda is None or torch.cuda.get_device_capability()[0] < 8:
            parser.error("requires NVIDIA CUDA with native BF16 support (SM80 or newer)")
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cuda.matmul.allow_bf16_reduced_precision_reduction = False
    else:
        torch.set_num_threads(2)
    torch.use_deterministic_algorithms(True)
    directory = args.data_dir
    if directory is None and (HERE.parent / "inference" / "optdigits.tra").is_file():
        directory = HERE.parent / "inference"
    data = datasets(directory, device)
    if args.smoke:
        for width in WIDTHS:
            row = fit(data, width, SEEDS[0], "fp32", 1)
            if row["train"]["loss"] >= row["before"]["loss"]:
                raise RuntimeError("CPU smoke loss did not decrease")
            print("CPU smoke", json.dumps(row), flush=True)
        return
    result = dict(schema=1, revision=REV, sha256={k: v[1] for k, v in FILES.items()},
                  python=platform.python_version(), torch=str(torch.__version__), cuda=torch.version.cuda,
                  gpu=torch.cuda.get_device_name(), sm=list(torch.cuda.get_device_capability()),
                  tf32=False, epochs=EPOCHS, batch=BATCH, lr=LR, weight_decay=DECAY,
                  train_n=len(data[0]), test_n=len(data[2]), runs=[])
    print("Training on", result["gpu"], flush=True)
    for width in WIDTHS:
        for precision in ("fp32", "bf16"):
            fit(data, width, 0, precision, 1)  # discarded warm-up, no reuse of optimizer state
        for i, seed in enumerate(SEEDS):
            for precision in (("fp32", "bf16") if i == 0 else ("bf16", "fp32")):
                row = fit(data, width, seed, precision, EPOCHS)
                result["runs"].append(row)
                print(width, seed, precision, row["test"]["correct"], "/1797", row["wall_s"], "s", flush=True)
    payload = json.dumps(result, allow_nan=False, separators=(",", ":")) + "\n"
    if len(payload.encode()) >= 12000:
        raise RuntimeError("unexpected record size")
    tmp = HERE / "results.json.tmp"
    tmp.write_bytes(payload.encode())
    tmp.replace(HERE / "results.json")
    print("results.json", len(payload), "bytes")


if __name__ == "__main__":
    main()
