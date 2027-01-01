"""Run the v2.5 end-to-end comparison against v2.4's unchanged D path."""

import time

START = time.perf_counter()
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile

import numpy as np
import torch
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import train_verify25 as audit
from release24 import training24 as old

cfg = audit.prev
require = audit.require


@torch.no_grad()
def batched_score(model, val):
    """Use the base decoder's FP32 embedding and residual path with causal SDPA."""
    model.eval()
    logits = old.Decoder.forward(model, val[:, :-1], True)
    nll = F.cross_entropy(logits.flatten(0, 1), val[:, 1:].reshape(-1))
    model.train()
    return nll.item()


def packed_copy(tensors, device):
    """Transfer one contiguous allocation and preserve each named tensor's shape and order."""
    flat = torch.cat([x.detach().reshape(-1) for x in tensors])
    packed = flat.to(device)
    return [
        chunk.view_as(x) for chunk, x in zip(packed.split([t.numel() for t in tensors]), tensors)
    ]


def snapshot(model):
    items = dict(model.named_parameters())
    return dict(zip(items, packed_copy(list(items.values()), "cpu")))


def fingerprint(state):
    h = hashlib.sha256()
    for name, value in state.items():
        h.update(name.encode())
        h.update(memoryview(value.numpy()).cast("B"))
    return h.hexdigest()


def coverage(model, opt, before, after):
    """Preserve the previous audit, including all moment bytes and final gradient norms."""
    params = list(model.parameters())
    norms = torch.stack([p.grad.detach().norm() for p in params if p.grad is not None]).tolist()
    lo, hi = old.prior.step_range(model, opt)
    keys = ("exp_avg", "exp_avg_sq")
    moments = [opt.state[p][k] for p in params for k in keys]
    require(
        all(
            t.dtype == torch.float32 and t.shape == params[i // 2].shape
            for i, t in enumerate(moments)
        ),
        "invalid moment layout",
    )
    packed = packed_copy(moments, "cpu")
    h = hashlib.sha256()
    changes = 0
    for i, (name, tensor) in enumerate(after.items()):
        arr = tensor.numpy()
        require(np.isfinite(arr).all(), "non-finite trained weight")
        changes += int(not np.array_equal(before[name].numpy(), arr))
        for j, key in enumerate(keys):
            a = packed[2 * i + j].numpy()
            require(np.isfinite(a).all() and (a != 0).any(), "invalid optimizer state")
            if j:
                require(a.min() >= 0, "negative second moment")
            h.update(name.encode())
            h.update(key.encode())
            h.update(memoryview(a).cast("B"))
    return dict(
        trainable=sum(p.requires_grad for p in params),
        parameters=sum(p.numel() for p in params),
        gradients=sum(0 < x < float("inf") for x in norms),
        changed=changes,
        steps_min=lo,
        steps_max=hi,
        moment_pairs=len(packed) // 2,
        moments_sha256=h.hexdigest(),
    )


def checkpoint(state, path, val):
    torch.save(state, path)
    stored = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    # Construct only the original architecture. Assign all persisted weights from disk.
    with torch.device("meta"):
        restored = old.Decoder()
    weights = dict(zip(stored, packed_copy(list(stored.values()), val.device)))
    restored.load_state_dict(weights, strict=True, assign=True)
    # This non-persistent causal mask is the sole buffer omitted from the checkpoint.
    restored.future = torch.ones(
        old.CONTEXT, old.CONTEXT, dtype=torch.bool, device=val.device
    ).triu(1)
    with path.open("rb") as f:
        file_hash = hashlib.file_digest(f, "sha256").hexdigest()
    return dict(
        checkpoint_sha256=file_hash,
        reload_sha256=fingerprint(snapshot(restored)),
        reload_nll=old.evaluate(restored, val),
    )


def run_e(seed, train, val, path, meter, steps):
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    start_mj = meter.mj()
    start = time.perf_counter()
    torch.manual_seed(seed)
    model = old.GroupDecoder().cuda()
    opt = torch.optim.AdamW(
        model.parameters(),
        lr=old.CONFIG["lr"],
        weight_decay=old.CONFIG["weight_decay"],
        fused=True,
        foreach=False,
        capturable=True,
    )
    before = snapshot(model)
    data = old.batches(cfg.schedule(train, seed, steps), "cuda").view(
        steps, old.BATCH, old.CONTEXT + 1
    )
    original_hash = audit.digest(data.byte().cpu().numpy().tobytes())
    observed = torch.empty_like(data)
    checks, losses = [], []

    def validate(step):
        batched = batched_score(model, val) if step else None
        explicit = step in (0, steps) or audit.near_target(batched)
        nll = old.evaluate(model, val) if explicit else batched
        if explicit and step:
            require(abs(batched - nll) <= audit.TOLERANCE, f"FP32 scorer mismatch at update {step}")
        lo, hi = old.prior.step_range(model, opt) if step else (0, 0)
        require(lo == hi == step, f"step {step}: optimizer counter range {lo}..{hi}")
        checks.append(
            dict(
                step=step,
                nll=nll,
                steps_min=lo,
                steps_max=hi,
                explicit=explicit,
                batched_nll=batched,
                seconds=time.perf_counter() - start,
            )
        )

    validate(0)
    for i in range(cfg.WARM):
        observed[i].copy_(data[i])
        losses.append(old.update(model, opt, data[i], True))
    pre = old.prior.step_range(model, opt)
    capture_start = time.perf_counter()
    static = data[cfg.WARM : cfg.WARM + cfg.GROUP].clone()
    graph = torch.cuda.CUDAGraph()
    opt.zero_grad(set_to_none=True)
    with torch.cuda.graph(graph, stream=torch.cuda.current_stream()):
        static_loss = old.update_group(model, opt, static)
    post = old.prior.step_range(model, opt)
    capture_seconds = time.perf_counter() - capture_start
    require(pre == post == [cfg.WARM, cfg.WARM], "capture consumed an optimizer update")
    replays = 0
    for i in range(cfg.WARM, steps, cfg.GROUP):
        end = i + cfg.GROUP
        static.copy_(data[i:end])
        observed[i:end].copy_(static)
        graph.replay()
        losses.append(static_loss.clone())
        replays += 1
        if end % cfg.INTERVAL == 0:
            validate(end)
    consumed = audit.digest(observed.byte().cpu().numpy().tobytes())
    require(original_hash == consumed, "consumed batches differ from plan")
    after = snapshot(model)
    stats = coverage(model, opt, before, after)
    trace = torch.cat([x.reshape(-1) for x in losses]).tolist()
    initial, final = fingerprint(before), fingerprint(after)
    checkpoint_start = time.perf_counter()
    restored = checkpoint(after, path, val)
    torch.cuda.synchronize()
    checkpoint_seconds = time.perf_counter() - checkpoint_start
    require(
        restored["reload_sha256"] == final and restored["reload_nll"] == checks[-1]["nll"],
        "model reload mismatch",
    )
    complete_seconds = time.perf_counter() - start
    end_mj = meter.mj()
    return dict(
        arm="E",
        batches_sha256=original_hash,
        consumed_sha256=consumed,
        checks=checks,
        losses=trace,
        target=old.prior.first_hit(checks),
        initial_nll=checks[0]["nll"],
        val_nll=checks[-1]["nll"],
        initial_sha256=initial,
        final_sha256=final,
        start_mj=start_mj,
        end_mj=end_mj,
        peak_bytes=torch.cuda.max_memory_allocated(),
        complete_seconds=complete_seconds,
        checkpoint_seconds=checkpoint_seconds,
        eager_updates=cfg.WARM,
        replays=replays,
        pre_capture_steps=pre,
        post_capture_steps=post,
        capture_seconds=capture_seconds,
        **stats,
        **restored,
    )


def main(boundary=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--monitor", help="Optional Windows executable to sample outside each run")
    parser.add_argument("--steps", type=int, choices=cfg.BUDGETS, default=640)
    args = parser.parse_args()
    require(
        not args.scratch.resolve().is_relative_to(audit.ROOT),
        "scratch must be outside the repository",
    )
    require(
        torch.cuda.device_count() == 1 and torch.cuda.is_bf16_supported(),
        "need exactly one visible BF16-capable CUDA device",
    )
    torch.set_num_threads(1)
    torch.backends.cuda.matmul.allow_tf32 = False
    train, val_raw, manifest = old.corpus()
    args.scratch.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="train250-", dir=args.scratch))
    with old.Meter() as meter, torch.cuda.stream(torch.cuda.Stream()):
        val = old.batches(val_raw, "cuda")
        report = dict(
            schema=audit.SCHEMA,
            config=audit.configuration(args.steps),
            corpus=manifest,
            pairs=[],
            validation_sha256=audit.digest(val.byte().cpu().numpy().tobytes()),
            val_tokens=val.size(0) * old.CONTEXT,
            torch=str(torch.__version__),
            python=platform.python_version(),
            cuda=torch.version.cuda,
            gpu=torch.cuda.get_device_name(),
            driver=meter.driver,
            game_monitor=bool(args.monitor),
            boundary_hook=boundary is not None,
        )
        old.prior.warmup(train, val)
        report["setup_seconds"] = time.perf_counter() - START
        for seed, order in zip(old.SEEDS, audit.ORDERS):
            pair = dict(seed=seed, runs=[])
            report["pairs"].append(pair)
            for arm in order:
                print(f"seed={seed} arm={arm} updates={args.steps} starting", flush=True)
                if boundary:
                    boundary(seed, arm, "before")
                busy = old.prior.competing_task(args.monitor)
                path = scratch / f"{seed}-{arm}.pt"
                try:
                    row = (
                        old.run("D", seed, train, val, path, meter, args.steps)
                        if arm == "D"
                        else run_e(seed, train, val, path, meter, args.steps)
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"training failed for seed {seed}, arm {arm}, {args.steps} updates. "
                        "Inspect the chained error and scratch progress."
                    ) from exc
                row.update(
                    game_start=busy,
                    game_end=old.prior.competing_task(args.monitor),
                    targets=cfg.targets(row["checks"]),
                    updates_per_replay=cfg.GROUP,
                )
                pair["runs"].append(row)
                old.save(scratch / "progress.json", report)
                if boundary:
                    boundary(seed, arm, "after")
                audit.audit_run(
                    row, args.steps, audit.digest(cfg.schedule(train, seed, args.steps)), 0
                )
                print(
                    seed,
                    arm,
                    round(row["complete_seconds"], 3),
                    "s",
                    round(row["val_nll"], 5),
                    "nats",
                    row["targets"],
                    flush=True,
                )
    report["campaign_seconds"] = time.perf_counter() - START
    summary = audit.verify(report)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    old.save(args.out, report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
