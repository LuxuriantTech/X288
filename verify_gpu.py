"""Device checks on all 4096 W12 patterns, projection arithmetic and request isolation."""

import argparse
import json
from pathlib import Path
import numpy as np
from device import GPU
from engine import Engine, Route, split12, group8, require
from native import Libraries
from model import qwen


def kernels():
    rng = np.random.default_rng(9001)
    results = []
    with GPU() as g:
        bits = np.arange(4096, dtype="<u2").reshape(32, 128)
        words = ((bits % 2048) * 8 + (bits // 2048) * 32768).astype("<u2")
        lo, hi = split12(words.view("<f2").astype("f"))
        z = g.alloc(8192)
        g.launch("restore12", 4, 256, g.upload(lo), g.upload(hi), z, 4096)()
        require(np.array_equal(g.read(z, words.shape, np.uint16), words), "W12 exhaustive")
        for bad in (2.0, -2.0, np.inf, np.nan):
            try:
                split12(np.full((1, 128), bad, dtype=np.float32))
            except ValueError:
                continue
            raise AssertionError("Invalid weight accepted")
        # Include the largest representable magnitude and ties to even.
        floats = np.array([0, 4, 12, 20, 28, 0x3FF8, 0x8004, 0x800C], "<u2").view("<f2").astype("f")
        low, hi = split12(floats[None, :])
        g.launch("restore12", 1, 256, g.upload(low), g.upload(hi), z, 8)()
        require(
            g.read(z, (8,), np.uint16).tolist() == [0, 0, 16, 16, 32, 0x3FF8, 0x8000, 0x8010],
            "W12 ties",
        )
        for k in (1024, 2048, 3072):
            a = rng.standard_normal(k, dtype=np.float32).astype("<f2")
            x = g.upload(a)
            mat = rng.standard_normal((64, k), dtype=np.float32) * 0.05
            for mode in (1, 4, 12):
                if mode == 12:
                    lo, hi = split12(mat)
                    base = mat.astype("<f2").view("<u2")
                    expected = (
                        ((np.rint((base & 32767) / 8).astype("<u2") * 8) | (base & 32768))
                        .view("<f2")
                        .astype("f")
                    )
                else:
                    lo, hi = group8(mat, mode == 4)
                    if mode == 4:
                        q = np.empty((64, k), dtype=np.int8)
                        q[:, ::2] = (lo & 15).reshape(64, -1)
                        q[:, 1::2] = (lo >> 4).reshape(64, -1)
                        q[q >= 8] -= 16
                    else:
                        q = lo
                    expected = (
                        q.astype("f").reshape(len(hi), -1) * hi.astype("f")[:, None]
                    ).reshape(64, k)
                l, h = g.upload(lo), g.upload(hi)
                out = g.alloc(64 * k * 2)
                name = {1: "restore", 4: "restore4", 12: "restore12"}[mode]
                g.launch(name, 64 * k // 1024, 256, l, h, out, 64 * k)()
                require(
                    np.array_equal(g.read(out, (64, k), np.float16), expected.astype("e")), "unpack"
                )
                ref = expected.astype(np.float64) @ a.astype(np.float64)
                for vec in (1, 2, 4):
                    for threads in (64, 128, 256):
                        f32 = int(mode != 4)
                        g.launch(
                            f"proj_{mode}_{vec}",
                            64 * 32 // threads,
                            threads,
                            l,
                            h,
                            x,
                            z,
                            64,
                            k,
                            f32,
                        )()
                        actual = g.read(z, ref.shape, np.float32 if f32 else np.float16)
                        err = float(abs(actual - ref).max())
                        require(
                            np.allclose(actual, ref, rtol=6e-4 if not f32 else 1e-5, atol=1e-5),
                            "projection",
                        )
                        results.append(dict(k=k, mode=mode, vec=vec, threads=threads, error=err))
    return results


def requests(w):
    with GPU() as g, Libraries(g) as l:
        engine = Engine(l, w, 160, (0,))
        prefix = list(range(128))
        ids = list(range(128, 160))
        with (
            engine.prepare(Route("A", 0, "fp16"), prefix) as a,
            engine.prepare(Route("B", 0, "cudnn"), prefix) as b,
        ):
            initial = a.generate(prefix, 33)
            b.generate(ids + prefix[:96], 8)
            try:
                a.advance()
            except ValueError:
                pass
            else:
                raise AssertionError("Lost cache accepted")
            require(a.generate(prefix, 33) == initial, "Reused cache affected output")
            for bad, count in (
                (prefix, 34),
                ([-1] + prefix[1:], 5),
                ([151936] + prefix[1:], 5),
                (prefix[:-1], 1),
            ):
                try:
                    a.generate(bad, count)
                except ValueError:
                    continue
                raise AssertionError("Boundary error accepted")
            # No host transfers during an unbroken autoregressive run.
            writes, reads = [], []
            upload, read = g.write, g.read

            def measured_write(p, x):
                writes.append(x.nbytes)
                upload(p, x)

            def measured_read(p, shape, dtype=np.float32):
                data = read(p, shape, dtype)
                reads.append(data.nbytes)
                return data

            g.write, g.read = measured_write, measured_read
            require(a.generate(prefix, 33) == initial, "Instrumented output mismatch")
            require(writes == reads == [(160 + 17) * 4], "Unexpected wrapper transfers")
            return dict(
                boundary_rejections=5,
                generated=len(initial),
                explicit_uploads=writes,
                explicit_reads=reads,
                reused=True,
                device=g.info,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    values = dict(
        projections=kernels(), w12_codes=4096, requests=requests(qwen.load(args.model_dir))
    )
    print("Device checks", len(values["projections"]), values["requests"])
    args.out.parent.mkdir(exist_ok=True, parents=True)
    args.out.write_text(
        json.dumps(values, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n"
    )
