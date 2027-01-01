"""Run a fixed paired full-parameter training campaign. See TRAINING.md."""

import time

START = time.perf_counter()
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile

import torch
from torch import nn
import torch.nn.functional as F

from train_audit import (
    BATCH,
    CONFIG,
    CONTEXT,
    DEPTH,
    HEADS,
    ORDERS,
    ROOT,
    SEEDS,
    STEPS,
    WIDTH,
    corpus,
    digest,
    require,
    sample,
    verify,
)


class Block(nn.Module):
    def __init__(self):
        super().__init__()
        self.norm, self.ffnorm = nn.LayerNorm(WIDTH), nn.LayerNorm(WIDTH)
        self.qkv = nn.Linear(WIDTH, WIDTH * 3, bias=False)
        self.proj = nn.Linear(WIDTH, WIDTH, bias=False)
        self.ff = nn.Sequential(
            nn.Linear(WIDTH, WIDTH * 4, bias=False),
            nn.GELU(),
            nn.Linear(WIDTH * 4, WIDTH, bias=False),
        )

    def forward(self, x, mask, sdpa):
        b, t, d = x.shape
        q, k, v = self.qkv(self.norm(x)).view(b, t, 3, HEADS, d // HEADS).permute(2, 0, 3, 1, 4)
        if sdpa:
            y = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        else:
            scores = (q @ k.transpose(-2, -1)) * (q.size(-1) ** -0.5)
            p = scores.masked_fill(mask, -torch.inf).softmax(dim=-1).to(v.dtype)
            y = p @ v
        x = x + self.proj(y.transpose(1, 2).reshape(b, t, d))
        return x + self.ff(self.ffnorm(x))


class Decoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.embed = nn.Embedding(256, WIDTH)
        self.pos = nn.Embedding(CONTEXT, WIDTH)
        self.layers = nn.ModuleList(Block() for _ in range(DEPTH))
        self.output = nn.Sequential(nn.LayerNorm(WIDTH), nn.Linear(WIDTH, 256, bias=False))
        self.register_buffer(
            "future", torch.ones(CONTEXT, CONTEXT, dtype=torch.bool).triu(1), persistent=False
        )
        for p in self.parameters():
            if p.ndim == 2:
                nn.init.normal_(p, std=0.02)

    def forward(self, x, sdpa):
        t = x.size(1)
        x = self.embed(x) + self.pos.weight[:t]
        for layer in self.layers:
            x = layer(x, self.future[:t, :t], sdpa)
        return self.output(x)


def optimizer(model, fast):
    return torch.optim.AdamW(
        model.parameters(),
        lr=CONFIG["lr"],
        weight_decay=CONFIG["weight_decay"],
        foreach=not fast,
        fused=fast,
    )


def update(model, opt, batch, fast):
    opt.zero_grad(set_to_none=True)
    with torch.autocast("cuda", dtype=torch.bfloat16, enabled=batch.is_cuda):
        logits = model(batch[:, :-1], fast)
        loss = F.cross_entropy(logits.flatten(0, 1), batch[:, 1:].reshape(-1))
    loss.backward()
    opt.step()
    return loss.detach()


@torch.no_grad()
def evaluate(model, val):
    # Both arms use identical FP32 explicit causal attention and equal token weights.
    model.eval()
    total = sum(
        F.cross_entropy(
            model(b[:, :-1], False).flatten(0, 1), b[:, 1:].reshape(-1), reduction="sum"
        ).double()
        for b in val.split(BATCH)
    )
    model.train()
    return (total / (val.shape[0] * (val.shape[1] - 1))).item()


def snapshot(model):
    return {k: v.detach().to("cpu", copy=True) for k, v in model.named_parameters()}


def fingerprint(state):
    h = hashlib.sha256()
    for name, tensor in state.items():
        h.update(name.encode())
        h.update(tensor.contiguous().numpy().tobytes())
    return h.hexdigest()


def batches(raw, device):
    return (
        torch.frombuffer(bytearray(raw), dtype=torch.uint8)
        .reshape(-1, CONTEXT + 1)
        .to(device, torch.long)
    )


def warmup(train):
    data = batches(sample(train, 23), "cuda")[:BATCH]
    for fast in (False, True):
        m = Decoder().cuda()
        opt = optimizer(m, fast)
        for _ in range(5):
            update(m, opt, data, fast)
        torch.cuda.synchronize()


def coverage(model, opt, before, after):
    require(all(torch.isfinite(t).all().item() for t in after.values()), "invalid weights")
    parameters = list(model.parameters())
    norms = [p.grad.detach().norm() for p in parameters if p.grad is not None]
    gradients = sum(math_is_finite_positive(x) for x in torch.stack(norms).tolist())
    counts = [int(opt.state[p]["step"].item()) for p in parameters]
    return dict(
        trainable=sum(p.requires_grad for p in parameters),
        parameters=sum(p.numel() for p in parameters),
        gradients=gradients,
        changed=sum(not torch.equal(before[k], v) for k, v in after.items()),
        steps_min=min(counts),
        steps_max=max(counts),
    )


def math_is_finite_positive(x):
    return 0 < x < float("inf")


def checkpoint(state, path, val):
    torch.save(state, path)
    restored = Decoder()
    restored.load_state_dict(torch.load(path, map_location="cpu", weights_only=True), strict=True)
    restored.to(val.device)
    return dict(
        checkpoint_sha256=digest(path.read_bytes()),
        reload_sha256=fingerprint(snapshot(restored)),
        reload_nll=evaluate(restored, val),
    )


def run(arm, seed, train, val, path, meter):
    started = time.perf_counter()
    fast = arm == "B"
    torch.manual_seed(seed)
    m = Decoder().cuda()
    opt = optimizer(m, fast)
    before = snapshot(m)
    data = batches(sample(train, seed), "cuda").view(STEPS, BATCH, CONTEXT + 1)
    actual = digest(data.byte().cpu().numpy().tobytes())
    torch.cuda.synchronize()
    start_val = time.perf_counter()
    initial_nll = evaluate(m, val)
    validation_seconds = time.perf_counter() - start_val
    losses = []
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    temp = meter.temperature()
    start_mj = meter.mj()
    t = time.perf_counter()
    for batch in data.unbind():
        losses.append(update(m, opt, batch, fast))
    torch.cuda.synchronize()
    seconds = time.perf_counter() - t
    end_mj = meter.mj()
    end_temp = meter.temperature()
    peak = torch.cuda.max_memory_allocated()
    start_val = time.perf_counter()
    val_nll = evaluate(m, val)
    validation_seconds += time.perf_counter() - start_val
    after = snapshot(m)
    audit = coverage(m, opt, before, after)
    start_ckpt = time.perf_counter()
    reload_stats = checkpoint(after, path, val)
    checkpoint_seconds = time.perf_counter() - start_ckpt
    result = dict(
        arm=arm,
        batches_sha256=actual,
        initial_sha256=fingerprint(before),
        final_sha256=fingerprint(after),
        losses=torch.stack(losses).tolist(),
        initial_nll=initial_nll,
        val_nll=val_nll,
        seconds=seconds,
        validation_seconds=validation_seconds,
        checkpoint_seconds=checkpoint_seconds,
        start_mj=start_mj,
        end_mj=end_mj,
        start_c=temp,
        end_c=end_temp,
        peak_bytes=peak,
        **audit,
        **reload_stats,
    )
    result["complete_seconds"] = time.perf_counter() - started
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--monitor", help="Optional Windows process to sample at each run boundary")
    args = parser.parse_args()
    from bench24 import competing_task

    require(
        not args.scratch.resolve().is_relative_to(ROOT), "scratch must be outside the repository"
    )
    require(
        torch.cuda.device_count() == 1 and torch.cuda.is_bf16_supported(),
        "one BF16 CUDA device required",
    )
    torch.set_num_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    sys.path.insert(0, str(ROOT))
    from meter import Meter

    train, val_raw, manifest = corpus()
    val = batches(val_raw, "cuda")
    args.scratch.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="train24-", dir=args.scratch))
    with Meter() as meter:
        report = dict(
            schema="x288-training-24",
            config=CONFIG,
            corpus=manifest,
            pairs=[],
            validation_sha256=digest(val.byte().cpu().numpy().tobytes()),
            val_tokens=val.size(0) * CONTEXT,
            torch=str(torch.__version__),
            python=platform.python_version(),
            cuda=torch.version.cuda,
            gpu=torch.cuda.get_device_name(),
            driver=meter.driver,
            game_monitor=bool(args.monitor),
        )
        warmup(train)
        report["setup_seconds"] = time.perf_counter() - START
        for seed, order in zip(SEEDS, ORDERS):
            pair = dict(seed=seed, runs=[])
            report["pairs"].append(pair)
            for arm in order:
                busy = competing_task(args.monitor)
                row = run(arm, seed, train, val, scratch / f"{seed}-{arm}.pt", meter)
                row.update(game_start=busy, game_end=competing_task(args.monitor))
                pair["runs"].append(row)
                print(
                    seed,
                    arm,
                    round(row["seconds"], 3),
                    "s",
                    round(row["val_nll"], 5),
                    "nats",
                    flush=True,
                )
                (scratch / "progress.json").write_text(
                    json.dumps(report, allow_nan=False), encoding="utf-8"
                )
    report["campaign_seconds"] = time.perf_counter() - START
    summary = verify(report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
