"""Separate eager versus captured training, including initialization and checkpoint replay."""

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

from bench24 import competing_task
from graph_audit import CONFIG, INTERVAL, ORDERS, WARM, first_hit, verify
from train24 import (
    BATCH,
    CONTEXT,
    ROOT,
    SEEDS,
    STEPS,
    Decoder,
    batches,
    checkpoint,
    corpus,
    coverage,
    digest,
    evaluate,
    fingerprint,
    optimizer,
    require,
    sample,
    snapshot,
    update,
)


def step_range(model, opt):
    counts = torch.stack([opt.state[p]["step"] for p in model.parameters()]).tolist()
    require(all(v == int(v) for v in counts), "invalid optimizer count")
    return [int(min(counts)), int(max(counts))]


def moments(model, opt):
    """Check all first and second moments and retain their raw FP32 digest."""
    h = hashlib.sha256()
    count = 0
    for name, p in model.named_parameters():
        for key in ("exp_avg", "exp_avg_sq"):
            value = opt.state[p][key].detach().cpu()
            require(
                value.shape == p.shape
                and value.dtype == torch.float32
                and torch.isfinite(value).all()
                and value.abs().max() > 0,
                "invalid optimizer state",
            )
            if key == "exp_avg_sq":
                require(value.min() >= 0, "negative second moment")
            h.update(name.encode())
            h.update(key.encode())
            h.update(value.contiguous().numpy().tobytes())
        count += 1
    return dict(moment_pairs=count, moments_sha256=h.hexdigest())


def run(arm, seed, train, val, path, meter):
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    start_mj = meter.mj()
    start = time.perf_counter()
    torch.manual_seed(seed)
    model = Decoder().cuda()
    if arm == "B":
        opt = optimizer(model, True)
    else:
        opt = torch.optim.AdamW(
            model.parameters(),
            lr=CONFIG["lr"],
            weight_decay=CONFIG["weight_decay"],
            fused=True,
            foreach=False,
            capturable=True,
        )
    before = snapshot(model)
    data = batches(sample(train, seed), "cuda").view(STEPS, BATCH, CONTEXT + 1)
    original_hash = digest(data.byte().cpu().numpy().tobytes())
    observed = torch.empty_like(data)
    checks, losses = [], []

    def validate(step):
        nll = evaluate(model, val)
        lo, hi = step_range(model, opt) if step else (0, 0)
        require(lo == hi == step, "unexpected optimizer count")
        checks.append(
            dict(
                step=step, nll=nll, steps_min=lo, steps_max=hi, seconds=time.perf_counter() - start
            )
        )

    validate(0)
    graph = None
    eager = replays = 0
    capture_seconds = 0.0
    pre = post = None
    for index, batch in enumerate(data.unbind()):
        if arm == "C" and index == WARM:
            pre = step_range(model, opt)
            capture_start = time.perf_counter()
            static = batch.clone()
            graph = torch.cuda.CUDAGraph()
            # Record against fixed addresses. Recording must leave step counters unchanged.
            opt.zero_grad(set_to_none=True)
            with torch.cuda.graph(graph, stream=torch.cuda.current_stream()):
                static_loss = update(model, opt, static, True)
            post = step_range(model, opt)
            capture_seconds = time.perf_counter() - capture_start
            require(pre == post == [WARM, WARM], "capture consumed an optimizer update")
        if graph is None:
            observed[index].copy_(batch)
            losses.append(update(model, opt, batch, True))
            eager += 1
        else:
            static.copy_(batch)
            observed[index].copy_(static)
            graph.replay()
            losses.append(static_loss.clone())
            replays += 1
        if (index + 1) % INTERVAL == 0:
            validate(index + 1)

    consumed = digest(observed.byte().cpu().numpy().tobytes())
    require(original_hash == consumed, "consumed batches differ from plan")
    after = snapshot(model)
    stats = coverage(model, opt, before, after)
    state = moments(model, opt)
    train_losses = torch.stack(losses).tolist()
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
        losses=train_losses,
        target=first_hit(checks),
        initial_nll=checks[0]["nll"],
        val_nll=checks[-1]["nll"],
        initial_sha256=initial,
        final_sha256=final,
        start_mj=start_mj,
        end_mj=end_mj,
        peak_bytes=torch.cuda.max_memory_allocated(),
        complete_seconds=complete_seconds,
        checkpoint_seconds=checkpoint_seconds,
        eager_updates=eager,
        replays=replays,
        pre_capture_steps=pre,
        post_capture_steps=post,
        capture_seconds=capture_seconds,
        **stats,
        **state,
        **restored,
    )


def warmup(train, val):
    # Shared startup loads the eager model and scoring kernels. No graph is captured here.
    model = Decoder().cuda()
    opt = optimizer(model, True)
    data = batches(sample(train, 23), "cuda")[:BATCH]
    for _ in range(WARM):
        update(model, opt, data, True)
    evaluate(model, val)
    torch.cuda.synchronize()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--monitor", help="Optional Windows process to sample at each run boundary")
    args = parser.parse_args()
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
    args.scratch.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="graph24-", dir=args.scratch))
    # One non-default stream handles both paths, including warmup, capture and replay.
    with Meter() as meter, torch.cuda.stream(torch.cuda.Stream()):
        val = batches(val_raw, "cuda")
        report = dict(
            schema="x288-training-graph-24",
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
        warmup(train, val)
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
                    round(row["complete_seconds"], 3),
                    "s",
                    round(row["val_nll"], 5),
                    "nats",
                    row["target"],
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
