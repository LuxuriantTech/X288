"""Select the projection launch geometry on an independent calibration prompt."""

from pathlib import Path
import argparse, json, random
from statistics import median
from engine import Engine, Route
from model import qwen
from native import Libraries
from device import GPU


def tune(model):
    paragraph = "Clouds gathered over the small observatory. A narrow stair led up to the dome, where two visitors waited for the evening tour. "
    prefix = model.tokenizer.encode(paragraph * 40).ids[:512]
    rng = random.Random(9107)
    with GPU() as gpu, Libraries(gpu) as lib:
        e = Engine(lib, model, 640, (0, 1, 4, 12))
        result = dict(device=gpu.info, libraries=lib.info, prefix=prefix, weights={})
        for w in (0, 1, 4, 12):
            configs = [(v, b) for v in (1, 2, 4) for b in (64, 128, 256)]
            if not w:
                configs.append((0, 128))
            rng.shuffle(configs)
            report = []
            for vec, block in configs:
                method = Route("search", w, "cudnn", vec, threads=block)
                with e.prepare(method, prefix) as m:
                    m.generate(prefix, 9)
                    times = []
                    for _ in range(5):
                        m.start(prefix)
                        times.append(gpu.time_us([m.decode], 16))
                    if e.state()[0] != 528:
                        raise AssertionError("Cursor")
                    report.append(dict(vec=vec, block=block, samples_us=times))
            pick = min(report, key=lambda r: median(r["samples_us"]))
            result["weights"][str(w)] = dict(
                bytes=e.weights[w].nbytes, sweep=report, selected=[pick["vec"], pick["block"]]
            )
            print(w, e.weights[w].nbytes, pick, flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.parent.mkdir(exist_ok=True, parents=True)
    a.out.write_text(
        json.dumps(tune(qwen.load(a.model_dir)), indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
