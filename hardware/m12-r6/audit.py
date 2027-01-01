"""Verify the R6 release without a network or GPU. Optional RTL replay needs Icarus."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import colab
import viewer


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def manifest():
    rows = []
    for path in ROOT.rglob("*"):
        if (not path.is_file() or path == ROOT / "SHA256SUMS" or
                "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")):
            continue
        need(not path.is_symlink(), "Unexpected symlink")
        rows.append((path.relative_to(ROOT).as_posix(), sha(path)))
    return "".join(f"{h}  {name}\n" for name, h in sorted(rows)).encode()


def read(path):
    return json.loads((ROOT / path).read_bytes())


def check_capture():
    h = read("host.json")
    scripts = {f"{kind}/run.py" for kind in ("sim", "training", "inference")}
    files = {f"inference/qwen3-{k}B.json" for k in ("0.6", "1.7", "4", "8", "14")}
    need(h["schema"] == "x288-m12-r6-host-v1" and h["scripts"] == {p: sha(p) for p in scripts},
         "Live script hashes")
    need({p.name for p in (ROOT / "inference").glob("*.json")} == {Path(p).name for p in files},
         "Checkpoint set")
    need(h["outputs"] == {p: sha(p) for p in files | {"sim/results.json", "training/results.json"}},
         "Captured file set or digest")
    name, memory, driver = h["hardware"].split(", ")
    need((name, memory, driver) == ("NVIDIA A100-SXM4-40GB", "40960", "580.82.07"), "Host mismatch")
    gpu = read("sim/results.json")["cuda"]
    need(gpu["device"] == name and gpu["capability"] == "8.0" and
         gpu["cupy"] == h["packages"]["cupy-cuda13x"], "CuPy environment")
    for p in files | {"training/results.json"}:
        obj = read(p)
        need((obj["gpu"], obj["python"], obj["torch"], obj["cuda"]) ==
             (name, h["python"], h["packages"]["torch"], "13.0"), "PyTorch environment")
        if p in files:
            need(all(obj[k] == h["packages"][k] for k in ("transformers", "safetensors")),
                 "Inference packages")
            need([r["input_tokens"] for r in obj["rows"]] == [45, 75, 56, 2131], "Token counts")
    actual = [read(f"inference/qwen3-{k}B.json")["summary"]["correct"] for k in ("0.6", "1.7", "4", "8", "14")]
    need(actual == [0, 2, 2, 4, 3], "Published strict scores")
    stats = read("bridge/results.json")["low"]
    totals = [sum(sum(r[2:]) for r in stats[i:i+2]) for i in range(0, 8, 2)]
    need(totals == [5914, 6282, 3674, 4042], "Reported bridge totals")
    return h


def deliverables(h):
    need(colab.NOTEBOOK.read_bytes() == colab.encode(), "Notebook drift")
    book = json.loads(colab.NOTEBOOK.read_bytes())
    scripts = {}
    for c in book["cells"]:
        if c["cell_type"] != "code":
            continue
        need(c["outputs"] == [] and c["execution_count"] is None, "Published cell has output")
        code = "".join(c["source"])
        if code.startswith("%%writefile "):
            head, code = code.split("\n", 1)
            path = head.split()[1]
            scripts[path] = hashlib.sha256((code.rstrip("\r\n") + "\n").encode()).hexdigest()
        compile(code, c["metadata"]["id"], "exec")
    need(scripts == h["scripts"], "Embedded code differs from Colab capture")
    need(viewer.FILE.read_bytes() == viewer.build(), "Explorer drift")
    ET.parse(ROOT / "architecture.svg")
    pdf = (ROOT / "X288-M12-R6-EN.pdf").read_bytes()
    need(pdf.startswith(b"%PDF-") and pdf.count(b"/Type /Page\n") == 14 and
         pdf.count(b"/Subtype /Link") == 8 and b"/DeviceRGB" not in pdf, "Report structure")


def main():
    cli = ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="Replay two sizes, four mutants and the tile experiment")
    mode.add_argument("--full", action="store_true", help="Add 64 and 256 cores to the live RTL replay")
    args = cli.parse_args()
    need((ROOT / "SHA256SUMS").read_bytes() == manifest(), "Archive file mismatch")
    deliverables(check_capture())
    rtl = ["--full"] if args.full else ["--rtl"] if args.rtl else []
    for cmd in (["rtl/audit.py", *rtl], ["sim/audit.py", "--require-gpu"],
                ["bridge/audit.py"] + (["--rtl"] if rtl else []),
                ["training/audit.py"], ["training/test_audit.py"],
                ["inference/audit.py"], ["inference/test_inference.py"]):
        subprocess.run([sys.executable, "-B", "-S", *cmd], cwd=ROOT, check=True)
    print("PASS M12 R6 | 256 simulated cores | 54 CUDA schedules | 8 training runs | 5 Qwen3 checkpoints")
    print("Host measurements on Colab A100 only. No timing or power measurement on X288 silicon.")


if __name__ == "__main__":
    main()
