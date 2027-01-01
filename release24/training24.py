"""Run X288's single-update and five-update CUDA training paths. See TRAINING.md."""

import time

START = time.perf_counter()
import argparse
import json
from pathlib import Path
import platform
import sys
import tempfile

import torch
from torch import nn
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import training_verify as audit

sys.path.insert(0, str(audit.ROOT / "studies" / "context24"))
import graph24 as prior
from train24 import (
    BATCH,
    CONFIG,
    CONTEXT,
    SEEDS,
    Decoder,
    batches,
    checkpoint,
    corpus,
    coverage,
    digest,
    evaluate,
    fingerprint,
    require,
    snapshot,
    update,
)
from meter import Meter


class ResidualNorm(nn.LayerNorm):
    """Keep the training activation and temporary affine views in the same BF16 dtype."""

    def forward(self, x):
        if x.dtype != torch.bfloat16:
            return super().forward(x)
        with torch.autocast(x.device.type, enabled=False):
            return F.layer_norm(
                x, self.normalized_shape, self.weight.bfloat16(), self.bias.bfloat16(), self.eps
            )


class GroupDecoder(Decoder):
    def __init__(self):
        super().__init__()
        for parent in (*self.layers, self.output):
            for name, layer in list(parent.named_children()):
                if isinstance(layer, nn.LayerNorm):
                    replacement = ResidualNorm(layer.normalized_shape, eps=layer.eps)
                    replacement.load_state_dict(layer.state_dict())
                    setattr(parent, name, replacement)

    def forward(self, x, sdpa):
        if not sdpa:
            return super().forward(x, False)  # unchanged FP32 scorer
        t = x.size(1)
        x = (self.embed(x) + self.pos.weight[:t]).bfloat16()
        for layer in self.layers:
            x = layer(x, self.future[:t, :t], True)
        return self.output(x)


def update_group(model, opt, block):
    # Each call exits autocast before the next update, so cached weight casts cannot go stale.
    return torch.stack([update(model, opt, batch, True) for batch in block.unbind()])


def run(arm, seed, train, val, path, meter, steps):
    if arm == "C" and steps == 640:
        return prior.run("C", seed, train, val, path, meter)
    width = audit.GROUP if arm == "D" else 1
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    start_mj = meter.mj()
    start = time.perf_counter()
    torch.manual_seed(seed)
    model = (GroupDecoder() if arm == "D" else Decoder()).cuda()
    opt = torch.optim.AdamW(
        model.parameters(),
        lr=CONFIG["lr"],
        weight_decay=CONFIG["weight_decay"],
        fused=True,
        foreach=False,
        capturable=True,
    )
    before = snapshot(model)
    data = batches(audit.schedule(train, seed, steps), "cuda").view(steps, BATCH, CONTEXT + 1)
    original_hash = digest(data.byte().cpu().numpy().tobytes())
    observed = torch.empty_like(data)
    checks, losses = [], []

    def validate(step):
        nll = evaluate(model, val)
        lo, hi = prior.step_range(model, opt) if step else (0, 0)
        require(lo == hi == step, f"step {step}: optimizer counter range {lo}..{hi}")
        checks.append(
            dict(
                step=step, nll=nll, steps_min=lo, steps_max=hi, seconds=time.perf_counter() - start
            )
        )

    validate(0)
    for i in range(audit.WARM):
        observed[i].copy_(data[i])
        losses.append(update(model, opt, data[i], True))
    pre = prior.step_range(model, opt)
    capture_start = time.perf_counter()
    static = data[audit.WARM : audit.WARM + width].clone()
    graph = torch.cuda.CUDAGraph()
    opt.zero_grad(set_to_none=True)
    try:
        with torch.cuda.graph(graph, stream=torch.cuda.current_stream()):
            static_loss = (
                update_group(model, opt, static)
                if width > 1
                else update(model, opt, static[0], True)
            )
        post = prior.step_range(model, opt)
    except Exception as exc:
        raise RuntimeError(
            f"CUDA graph capture failed at width {width}, after {audit.WARM} updates"
        ) from exc
    capture_seconds = time.perf_counter() - capture_start
    require(pre == post == [audit.WARM, audit.WARM], "capture consumed an optimizer update")
    replays = 0
    for i in range(audit.WARM, steps, width):
        try:
            static.copy_(data[i : i + width])
            observed[i : i + width].copy_(static)
            graph.replay()
            losses.append(static_loss.clone())
            replays += 1
            if (i + width) % audit.INTERVAL == 0:
                validate(i + width)
        except Exception as exc:
            raise RuntimeError(
                f"replay or validation at updates {i + 1}..{i + width} failed"
            ) from exc

    consumed = digest(observed.byte().cpu().numpy().tobytes())
    require(original_hash == consumed, "consumed batches differ from plan")
    after = snapshot(model)
    stats = coverage(model, opt, before, after)
    state = prior.moments(model, opt)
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
        arm=arm,
        batches_sha256=original_hash,
        consumed_sha256=consumed,
        checks=checks,
        losses=trace,
        target=prior.first_hit(checks),
        initial_nll=checks[0]["nll"],
        val_nll=checks[-1]["nll"],
        initial_sha256=initial,
        final_sha256=final,
        start_mj=start_mj,
        end_mj=end_mj,
        peak_bytes=torch.cuda.max_memory_allocated(),
        complete_seconds=complete_seconds,
        checkpoint_seconds=checkpoint_seconds,
        eager_updates=audit.WARM,
        replays=replays,
        pre_capture_steps=pre,
        post_capture_steps=post,
        capture_seconds=capture_seconds,
        **stats,
        **state,
        **restored,
    )


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )


def main(boundary=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--monitor", help="Optional Windows executable to sample outside each run")
    parser.add_argument("--steps", type=int, choices=audit.BUDGETS, default=640)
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
    train, val_raw, manifest = corpus()
    args.scratch.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="train240-", dir=args.scratch))
    with Meter() as meter, torch.cuda.stream(torch.cuda.Stream()):
        val = batches(val_raw, "cuda")
        report = dict(
            schema=audit.SCHEMA,
            config=audit.configuration(args.steps),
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
            boundary_hook=boundary is not None,
        )
        prior.warmup(train, val)
        report["setup_seconds"] = time.perf_counter() - START
        for seed, order in zip(SEEDS, audit.ORDERS):
            pair = dict(seed=seed, runs=[])
            report["pairs"].append(pair)
            for arm in order:
                print(f"seed={seed} arm={arm} updates={args.steps} starting", flush=True)
                if boundary:
                    boundary(seed, arm, "before")
                busy = prior.competing_task(args.monitor)
                try:
                    row = run(
                        arm, seed, train, val, scratch / f"{seed}-{arm}.pt", meter, args.steps
                    )
                except Exception as exc:
                    raise RuntimeError(
                        f"training failed for seed {seed}, arm {arm}, {args.steps} updates. "
                        "Inspect the chained CUDA error. Earlier complete runs are in scratch."
                    ) from exc
                row.update(
                    game_start=busy,
                    game_end=prior.competing_task(args.monitor),
                    targets=audit.targets(row["checks"]),
                    updates_per_replay=report["config"]["graph_width"][arm],
                )
                pair["runs"].append(row)
                save(scratch / "progress.json", report)
                if boundary:
                    boundary(seed, arm, "after")
                audit.audit_run(row, args.steps, digest(audit.schedule(train, seed, args.steps)), 0)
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
    save(args.out, report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
