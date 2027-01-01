"""Build the standalone R6 explorer from the evidence in this directory."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent
FILE = ROOT / "Explore-M12-R6.html"


def read(name):
    return json.loads((ROOT / name).read_bytes())


def build():
    models = sorted((read(p) for p in (ROOT / "inference").glob("qwen3-*.json")),
                    key=lambda m: m["parameters"])
    data = dict(models=models, bridge=read("bridge/results.json"), sim=read("sim/results.json")["cases"],
                fabric=read("rtl/results.json")["cases"], training=read("training/results.json")["runs"])
    source = (ROOT / "viewer.html.in").read_text(encoding="utf-8")
    graph = (ROOT / "architecture.svg").read_text(encoding="utf-8")
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return source.replace("{{DATA}}", payload).replace("{{GRAPH}}", graph).encode()


if __name__ == "__main__":
    FILE.write_bytes(build())
    print(FILE.name, FILE.stat().st_size)
