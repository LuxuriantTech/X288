"""Fetch or verify one pinned sharded Qwen3 checkpoint without importing model code."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.request import build_opener, HTTPRedirectHandler


class HTTPSOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise ValueError("Insecure download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, path, size, expected, opener):
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        partial = Path(tmp) / "asset"
        with opener.open(url, timeout=120) as src, partial.open("xb") as dst:
            while block := src.read(1 << 20):
                if dst.tell() + len(block) > size:
                    raise ValueError(f"Oversize response for {path.name}")
                dst.write(block)
                digest.update(block)
            if dst.tell() != size or digest.hexdigest() != expected:
                raise ValueError(f"Download failed verification for {path.name}")
        # Publish only complete, verified files. A concurrent creator wins.
        os.link(partial, path)


def fetch(size, root, verify_only=False):
    profile = json.loads(Path(__file__).with_name("profiles.json").read_bytes())[size]
    revision = profile["revision"]
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Invalid commit ID")
    missing = []
    for name, (length, expected) in profile["files"].items():
        if name not in ("LICENSE", "config.json", "tokenizer.json", "model.safetensors.index.json"):
            if not re.fullmatch(r"model-[0-9]{5}-of-[0-9]{5}\.safetensors", name):
                raise ValueError(f"Unexpected asset name {name!r}")
        if type(length) is not int or length <= 0 or not re.fullmatch("[0-9a-f]{64}", expected):
            raise ValueError(f"Invalid asset metadata for {name}")
        path = root / name
        if not os.path.lexists(path):
            missing.append((path, length, expected))
            continue
        if path.is_symlink() or not path.is_file() or path.stat().st_size != length:
            raise ValueError(f"Refusing unexpected local file: {path}")
        with path.open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
                raise ValueError(f"Refusing incorrect local SHA-256: {path}")
    if missing and verify_only:
        raise FileNotFoundError(missing[0][0])
    if missing:
        root.mkdir(parents=True, exist_ok=True)
        opener = build_opener(HTTPSOnly())
        for path, length, expected in missing:
            print(f"Fetching {path.name} ({length:,} bytes)", flush=True)
            url = f"https://huggingface.co/Qwen/Qwen3-{size}/resolve/{revision}/{path.name}"
            download(url, path, length, expected, opener)
    print(f"Verified Qwen3-{size} at {revision}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", choices=("1.7B", "4B", "8B"), required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--verify-only", action="store_true", help="No downloads or writes")
    args = parser.parse_args()
    fetch(args.size, args.model_dir, args.verify_only)
