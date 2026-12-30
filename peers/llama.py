"""Independent llama.cpp benchmark. Run only a trusted local b13368 distribution."""

from pathlib import Path
import argparse, hashlib, json, random, socket, subprocess, tempfile, time
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parents[1]
MODEL = "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031"


def bench(exe, model):
    with model.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL:
            raise ValueError("This benchmark requires the pinned Qwen Q8_0 GGUF")
    source = ROOT / "holdout/inputs.json"
    prompts = json.loads(source.read_bytes())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    command = [
        str(exe.resolve()),
        "-m",
        str(model.resolve()),
        "-ngl",
        "99",
        "-c",
        "512",
        "-np",
        "1",
        "-t",
        "1",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--no-webui",
        "--no-warmup",
        "--log-verbosity",
        "4",
        "--log-colors",
        "off",
        "--device",
        "CUDA0",
    ]
    opener = build_opener(ProxyHandler({}))

    def request(endpoint, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = Request(
            f"http://127.0.0.1:{port}/" + endpoint,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with opener.open(r, timeout=20) as res:
            return json.load(res)

    def sample(k):
        a = time.perf_counter_ns()
        r = request(
            "completion",
            dict(
                prompt=prompts[k]["prefix"],
                n_predict=32,
                cache_prompt=False,
                stream=False,
                ignore_eos=True,
                temperature=0,
                top_k=1,
                repeat_penalty=1.0,
                seed=823,
                return_tokens=True,
            ),
        )
        b = time.perf_counter_ns()
        t = r["timings"]
        if len(r["tokens"]) != 32 or t["prompt_n"] != 256 or t["predicted_n"] != 32:
            raise ValueError(f"Unexpected token counts {len(r['tokens'])} {t}")
        return {"ids": r["tokens"], "server": t, "request_ms": (b - a) / 1e6}

    with tempfile.TemporaryFile() as logs:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        child = subprocess.Popen(
            command,
            stdout=logs,
            stderr=logs,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
            cwd=exe.resolve().parent,
        )
        try:
            for i in range(160):
                if child.poll() is not None:
                    raise RuntimeError("Server exited")
                try:
                    if request("health").get("status") == "ok":
                        break
                except OSError:
                    pass
                time.sleep(0.25)
            else:
                raise TimeoutError("Server startup")
            sample(next(iter(prompts)))
            trials = []
            for j in range(3):
                order = list(prompts)
                random.Random(2101 + j).shuffle(order)
                trials.append({name: sample(name) for name in order})
                print("trial", j + 1, flush=True)
        except Exception:
            logs.seek(0)
            print(logs.read().decode(errors="replace")[-1400:])
            raise
        finally:
            if child.poll() is None:
                child.terminate()
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        logs.seek(0)
        text = logs.read().decode(errors="replace")
        notes = [
            s.strip()
            for s in text.splitlines()
            if ("offloaded" in s and "layers" in s)
            or "found 1 CUDA devices" in s
            or "Device 0:" in s
        ]
        if not any("offloaded 29/29 layers" in s for s in notes):
            print("Log chars", len(text), text[:670], flush=True)
            print([v[:200] for v in text.splitlines() if "cuda" in v.lower()][:12], flush=True)
            raise RuntimeError(f"Could not verify full layer offload {notes}")
    return dict(
        build="b13368",
        engine="llama.cpp",
        input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        model_sha256=MODEL,
        format="Q8_0",
        offload=notes,
        capacity=512,
        trials=trials,
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--exe", type=Path, required=True)
    a.add_argument("--gguf", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    p = a.parse_args()
    result = bench(p.exe, p.gguf)
    p.out.write_text(json.dumps(result, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    print(result["offload"])
