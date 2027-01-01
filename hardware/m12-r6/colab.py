"""Build the standalone, output-free Google Colab notebook. Uses only Python's standard library."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "X288-M12-R6-Colab.ipynb"


def build():
    cells = []

    def add(name, source, markdown=False):
        cell = dict(cell_type="markdown" if markdown else "code", metadata={"id": name},
                    source=source.strip("\n").splitlines(keepends=True))
        if not markdown:
            cell.update(outputs=[], execution_count=None)
        cells.append(cell)

    add("introduction", """# X288 M12 R6 | From 8 to 256 simulated cores
Run on a **G4 GPU** in Google Colab. Use **Runtime → Change runtime type**, select G4 and save. If Colab supplies an A100 instead, the notebook uses it and omits the 32B checkpoint. Both options consume compute units. Review the code and select the model sizes before running the notebook. Disconnect and delete your runtime when finished.

1. Replay resident projection tiles with CuPy, checked against integer arithmetic on the CPU.
2. Train all parameters of two classifiers in PyTorch. The two UCI files come from a fixed revision of the X288 repository.
3. Run Qwen3 inference in BF16 with pinned public weights. Each checkpoint is downloaded once per run and verified. All six sizes require about 125 GB of traffic. The cache for each size is temporary.
4. Save the evidence ZIP. Only test results, script hashes and machine specifications are exported.

The simulation counts cycles in a model. PyTorch uses the real NVIDIA GPU directly. Neither path measures an X288 chip. See the [design review](https://github.com/LuxuriantTech/X288/tree/m12-r6/hardware/m12-r6) for the separate RTL test, the method and limitations. No Drive mount, secret or access token is required.""", True)
    add("runtime", '''import hashlib, json, os, platform, shutil, subprocess, sys, tempfile, zipfile
from importlib import metadata
from pathlib import Path

sizes = ["0.6B", "1.7B", "4B", "8B", "14B", "32B"]
hardware = subprocess.check_output(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                   "--format=csv,noheader,nounits"], text=True).strip()
print(hardware)
is_g4 = "RTX PRO 6000" in hardware and "Blackwell" in hardware
assert is_g4 or "A100" in hardware, "Select G4 or A100"
if not is_g4:
    sizes = [size for size in sizes if size != "32B"]
print("Selected models", sizes)
root = Path(tempfile.mkdtemp(prefix="m12-r6-"))
os.chdir(root)
for kind in ("sim", "training", "inference"):
    Path(kind).mkdir()
packages = {}
for pkg in ("torch", "cupy-cuda12x", "cupy-cuda13x", "cupy", "numpy", "transformers",
            "safetensors", "tokenizers", "huggingface_hub"):
    try:
        packages[pkg] = metadata.version(pkg)
    except metadata.PackageNotFoundError:
        pass
print(packages, "free GiB", shutil.disk_usage(root).free >> 30)
info = dict(schema="x288-m12-r6-host-v1", hardware=hardware, packages=packages,
            python=platform.python_version(), scripts={}, outputs={})
env = dict(os.environ, HF_HUB_DISABLE_IMPLICIT_TOKEN="1", HF_HUB_DISABLE_PROGRESS_BARS="1",
           HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false", USE_TF="0",
           HF_HUB_DOWNLOAD_TIMEOUT="120")
def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def run(kind, size=None):
    script = f"{kind}/run.py"
    result = f"{kind}/" + (f"qwen3-{size}.json" if size else "results.json")
    info["scripts"][script] = digest(script)
    args = [sys.executable, "-B", "-u", script, "--gpu"]
    if size:
        args += ["--model", size]
    print(" ".join(args[3:]), flush=True)
    with tempfile.TemporaryDirectory(dir=root) as cache:
        proc = subprocess.run(args, env=dict(env, HF_HOME=cache), timeout=1200)
    if proc.returncode:
        print("FAILED", kind, size, proc.returncode)
        return False
    data = json.loads(Path(result).read_bytes())
    info["outputs"][result] = digest(result)
    if kind == "inference":
        print(data["model"], data["summary"], flush=True)
    elif kind == "training":
        print("Width, seed, precision, held-out correct, seconds")
        for r in data["runs"]:
            print(r["width"], r["seed"], r["precision"], r["test"]["correct"], r["wall_s"])
    else:
        print(data["cuda"]["device"], sum(len(c["rows"]) for c in data["cases"]), "schedules verified")
        for c in data["cases"]:
            print(c["mode"], c["k"], c["n"], "cycles at 256 cores",
                  [r["cycles"] for r in c["rows"] if r["cores"] == 256])
    return True''')
    for kind, title in (("sim", "Projection simulator"), ("training", "Full parameter training"),
                        ("inference", "Qwen3 inference")):
        src = (ROOT / kind / "run.py").read_text(encoding="utf-8")
        sha = hashlib.sha256(src.encode()).hexdigest()
        add(kind + "-title", f"## {title}\nSource code for {kind}/run.py. The next cell verifies the script before execution.", True)
        add(kind + "-source", f"%%writefile {kind}/run.py\n" + src)
        run = f'p = Path("{kind}/run.py")\np.write_bytes(p.read_bytes().rstrip(b"\\r\\n") + b"\\n")\n'
        run += f'assert digest("{kind}/run.py") == "{sha}", "Source mismatch"\n'
        if kind == "inference":
            run += '''for size in sizes:
    if shutil.disk_usage(root).free < (float(size[:-1]) * 2.12 + 4) * 1e9:
        print("Skipped due to disk space", size)
        continue
    if not run("inference", size):
        break'''
        else:
            run += f'run("{kind}")'
        add(kind + "-execute", run)
    add("export-title", "## Export the evidence\nCheck the list of successful runs before leaving the notebook. This archive excludes model weights, user identifiers and environment variables.", True)
    add("export", '''from google.colab import files
Path("host.json").write_text(json.dumps(info, indent=2, sort_keys=True) + "\\n")
archive = root / ("X288-M12-R6-G4.zip" if is_g4 else "X288-M12-R6-A100.zip")
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
    for path in ["host.json", *info["outputs"]]:
        z.write(path)
print("Completed", list(info["outputs"]))
print(archive.name, archive.stat().st_size, digest(archive))
files.download(str(archive))''')
    add("recovery", """If automatic downloads are blocked, run the cell below to print the same ZIP as Base64 with its SHA-256 digest. The output contains only the technical records listed above.""", True)
    add("backup", '''import base64
print("ARCHIVE_SHA256", digest(archive))
print("ARCHIVE_BASE64", base64.b64encode(archive.read_bytes()).decode())''')
    return dict(nbformat=4, nbformat_minor=0, metadata={"colab": {"provenance": []},
                "kernelspec": {"display_name": "Python 3", "name": "python3"},
                "accelerator": "GPU", "language_info": {"name": "python"}}, cells=cells)


def encode():
    return (json.dumps(build(), indent=1, ensure_ascii=False) + "\n").encode()


if __name__ == "__main__":
    NOTEBOOK.write_bytes(encode())
    print(NOTEBOOK.name, NOTEBOOK.stat().st_size)
