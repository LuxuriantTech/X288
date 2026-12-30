"""NumPy FP32 Qwen3-0.6B inference. Only the pinned checkpoint is accepted."""

import argparse
import copy
import hashlib
import json
import operator
import platform
import tempfile
import urllib.request
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np

REPO = "Qwen/Qwen3-0.6B"
REVISION = "c1899de289a04d12100db370d81485cdf75e47ca"
ASSETS = {
    "config.json": (726, "660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd"),
    "LICENSE": (11343, "832dd9e00a68dd83b3c3fb9f5588dad7dcf337a0db50f7d9483f310cd292e92e"),
    "tokenizer.json": (
        11422654,
        "aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4",
    ),
    "model.safetensors": (
        1503300328,
        "f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b",
    ),
}
LAYERS, GROUPS, RATIO, DIM, VOCAB = 28, 8, 2, 128, 151936
SCALE = np.float32(DIM**-0.5)


def _verify(path):
    size, expected = ASSETS[path.name]
    with path.open("rb") as f:
        if path.stat().st_size != size or hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected size or SHA-256 for {path}")


def _fetch(path):
    size, expected = ASSETS[path.name]
    url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{path.name}"
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        partial = Path(tmp.name)
    try:
        with urllib.request.urlopen(url, timeout=90) as src, partial.open("wb") as out:
            while block := src.read(1 << 20):
                if out.tell() + len(block) > size:
                    raise ValueError(f"Oversize response for {path.name}")
                out.write(block)
                digest.update(block)
            if out.tell() != size or digest.hexdigest() != expected:
                raise ValueError(f"Download did not match {path.name}")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


@dataclass
class Weights:
    tokenizer: object
    config: dict
    embedding: np.ndarray
    layers: list
    norm: np.ndarray
    inv_freq: np.ndarray


@dataclass
class State:
    keys: list
    values: list
    length: int
    logits: np.ndarray


def load(path, download=False):
    """Verify local assets, optionally obtaining missing files. Never execute remote code."""
    from tokenizers import Tokenizer

    root = Path(path)
    if download:
        root.mkdir(parents=True, exist_ok=True)
    for name in ASSETS:
        asset = root / name
        if download and not asset.exists():
            _fetch(asset)
        else:
            _verify(asset)
    config = json.loads((root / "config.json").read_bytes())
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tensors = root / "model.safetensors"
    with tensors.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        header = json.loads(f.read(size))

    def mapped(name):
        desc = header[name]
        if desc["dtype"] != "BF16":
            raise ValueError(f"Expected BF16 for {name}")
        return np.memmap(
            tensors,
            dtype="<u2",
            mode="r",
            shape=tuple(desc["shape"]),
            offset=8 + size + desc["data_offsets"][0],
        )

    def expand(name):
        # A BF16 bit pattern occupies the upper half of the corresponding FP32.
        bits = np.array(mapped(name), dtype=np.uint32)
        bits <<= 16
        return bits.view(np.float32)

    # This file serializes identical tied weights twice. Keep one FP32 matrix.
    inp, out = mapped("model.embed_tokens.weight"), mapped("lm_head.weight")
    if not config["tie_word_embeddings"] or any(
        not np.array_equal(inp[j : j + 2048], out[j : j + 2048]) for j in range(0, VOCAB, 2048)
    ):
        raise ValueError("Expected a tied output head")
    del inp, out
    embedding = expand("model.embed_tokens.weight")
    layers = []
    for i in range(LAYERS):
        prefix = f"model.layers.{i}."
        layers.append(
            {
                key[len(prefix) : -len(".weight")]: expand(key)
                for key in header
                if key.startswith(prefix)
            }
        )
    freq = 1.0 / (
        np.float32(config["rope_theta"]) ** (np.arange(0, DIM, 2, dtype=np.float32) / DIM)
    )
    return Weights(tokenizer, config, embedding, layers, expand("model.norm.weight"), freq)


def _norm(x, weight):
    rms = np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + np.float32(1e-6))
    return (x / rms) * weight


def _rotate(x, cos, sin):
    a, b = np.split(x, 2, axis=-1)
    return np.concatenate((a * cos - b * sin, b * cos + a * sin), axis=-1)


def _softmax(x):
    x -= x.max(axis=-1, keepdims=True)
    np.exp(x, out=x)
    x /= x.sum(axis=-1, keepdims=True)
    return x


def attention_cpu(layer, q, k, v):
    """Single-query GQA. Keys and values include the current position."""
    scores = (q @ k.swapaxes(1, 2)) * SCALE
    return _softmax(scores) @ v


def _causal(q, k, v):
    """Grouped prefill in short blocks to bound the score matrix allocation."""
    n = len(q)
    output = np.empty_like(q)
    for start in range(0, n, 64):
        end = min(start + 64, n)
        rows = q[start:end].transpose(1, 2, 0, 3)
        scores = (rows @ k[:, None, :end].swapaxes(-2, -1)) * SCALE
        future = np.arange(end)[None, :] > np.arange(start, end)[:, None]
        scores[:, :, future] = -np.inf
        result = _softmax(scores) @ v[:, None, :end]
        output[start:end] = result.transpose(2, 0, 1, 3)
    return output


def _forward(w, ids, state=None, attention_fn=None, device_position=None):
    n = len(ids)
    offset = 0 if state is None else state.length
    if device_position is not None:
        offset = device_position
    end = offset + n
    if n == 0 or offset < 0 or end > w.config["max_position_embeddings"]:
        raise ValueError("Empty input or invalid position")
    if any(t < 0 or t >= VOCAB for t in ids):
        raise ValueError("Token outside the model vocabulary")
    phases = np.arange(offset, end, dtype=np.float32)[:, None, None] * w.inv_freq
    cos, sin = np.cos(phases), np.sin(phases)
    x = w.embedding[ids]
    keys, values = [], []
    for i, block in enumerate(w.layers):
        h = _norm(x, block["input_layernorm"])
        q = (h @ block["self_attn.q_proj"].T).reshape(n, GROUPS * RATIO, DIM)
        k = (h @ block["self_attn.k_proj"].T).reshape(n, GROUPS, DIM)
        v = (h @ block["self_attn.v_proj"].T).reshape(n, GROUPS, DIM)
        q = _rotate(_norm(q, block["self_attn.q_norm"]), cos, sin).reshape(n, GROUPS, RATIO, DIM)
        k = _rotate(_norm(k, block["self_attn.k_norm"]), cos, sin)
        k = np.ascontiguousarray(k.transpose(1, 0, 2))
        v = np.ascontiguousarray(v.transpose(1, 0, 2))
        if state is None and device_position is None:
            context = _causal(q, k, v)
        else:
            if state is not None:
                k = np.concatenate((state.keys[i], k), axis=1)
                v = np.concatenate((state.values[i], v), axis=1)
            attention = attention_cpu if attention_fn is None else attention_fn
            context = np.asarray(attention(i, q[0], k, v))
            if (
                context.shape != (GROUPS, RATIO, DIM)
                or context.dtype != np.float32
                or not np.isfinite(context).all()
            ):
                raise ValueError(f"Invalid attention result in layer {i}")
        if device_position is None:
            keys.append(k)
            values.append(v)
        x += context.reshape(n, -1) @ block["self_attn.o_proj"].T
        h = _norm(x, block["post_attention_layernorm"])
        gate = h @ block["mlp.gate_proj"].T
        with np.errstate(over="ignore"):
            gate /= 1.0 + np.exp(-gate)
        x += (gate * (h @ block["mlp.up_proj"].T)) @ block["mlp.down_proj"].T

    logits = w.embedding @ _norm(x[-1], w.norm)
    if not np.isfinite(logits).all():
        raise FloatingPointError("Nonfinite logits")
    return State(keys, values, end, logits)


def prefill(w, ids):
    """Fully causal CPU prefill. The final row predicts the next token."""
    return _forward(w, [operator.index(t) for t in ids])


def step(w, state, token, attention_fn=None):
    """Consume one token, committing the new state only after all layers succeed."""
    new = _forward(w, [operator.index(token)], state, attention_fn)
    state.keys, state.values = new.keys, new.values
    state.length, state.logits = new.length, new.logits
    return state.logits


def step_device(w, position, token, attention_fn):
    """Use a caller-owned cache. Callback receives only the new [8,1,128] K/V rows.

    Position is the number of tokens already cached. The caller must handle any
    partial external writes if a callback fails, and advance length on success.
    """
    if not callable(attention_fn):
        raise TypeError("An external cache requires an attention callback")
    return _forward(
        w,
        [operator.index(token)],
        attention_fn=attention_fn,
        device_position=operator.index(position),
    ).logits


def selfcheck(w):
    """Test full-prefix recomputation, grouped attention, and callback integration."""
    prompt = "The capital of France is"
    ids = w.tokenizer.encode(prompt).ids
    initial = prefill(w, ids)
    if w.tokenizer.decode([int(initial.logits.argmax())]) != " Paris":
        raise AssertionError("Unexpected greedy completion of the short prompt")

    # Cross the causal prefill block boundary and evaluate two successive appends.
    prefix = ("The river runs through the city. " * 12) + prompt
    ids = w.tokenizer.encode(prefix).ids
    initial = prefill(w, ids)
    state = copy.deepcopy(initial)
    calls = []
    worst_attention = 0.0

    def checked_attention(layer, q, k, v):
        nonlocal worst_attention
        if (
            layer != len(calls) % LAYERS
            or q.shape != (8, 2, 128)
            or k.shape != v.shape
            or k.shape != (8, len(ids), 128)
            or not all(a.flags.c_contiguous and a.dtype == np.float32 for a in (q, k, v))
        ):
            raise AssertionError("Callback order or input contract failed")
        calls.append(layer)
        actual = attention_cpu(layer, q, k, v)
        # Distinct ordering and arithmetic from both NumPy matmul paths.
        qr = q.astype(np.float64).reshape(16, 128)
        kr, vr = (np.repeat(x.astype(np.float64), 2, axis=0) for x in (k, v))
        dots = np.einsum("hd,hnd->hn", qr, kr) / np.sqrt(128.0)
        probs = np.exp(dots - dots.max(axis=1, keepdims=True))
        reference = np.einsum("hn,hnd->hd", probs, vr) / probs.sum(axis=1, keepdims=True)
        diff = np.abs(actual.reshape(16, 128) - reference).max()
        worst_attention = max(worst_attention, float(diff))
        np.testing.assert_allclose(actual.reshape(16, 128), reference, atol=1e-4, rtol=1e-4)
        return actual

    errors = []
    for _ in range(2):
        ids.append(int(state.logits.argmax()))
        logits = step(w, state, ids[-1], checked_attention)
        reference = prefill(w, ids)
        errors.append(float(np.max(np.abs(logits - reference.logits))))
        if errors[-1] > 1e-3 or logits.argmax() != reference.logits.argmax():
            raise AssertionError("Decode and full recomputation disagree")

    if len(calls) != 2 * LAYERS or initial.length != len(ids) - 2 or state.length != len(ids):
        raise AssertionError("Unexpected callback count or cache length")
    if any(np.shares_memory(a, b) for a, b in zip(initial.keys, state.keys)):
        raise AssertionError("Cloned cache unexpectedly aliases the initial cache")

    external = copy.deepcopy(initial)

    def append_external(layer, q, k, v):
        if k.shape != (8, 1, 128) or k.shape != v.shape:
            raise AssertionError("Expected new rows only")
        for values, row in ((external.keys, k), (external.values, v)):
            values[layer] = np.concatenate((values[layer], row), axis=1)
        return attention_cpu(layer, q, external.keys[layer], external.values[layer])

    for token in ids[-2:]:
        external_logits = step_device(w, external.length, token, append_external)
        external.length += 1
    np.testing.assert_array_equal(external_logits, state.logits)

    def suppress_last(layer, q, k, v):
        return np.zeros_like(q) if layer == LAYERS - 1 else attention_cpu(layer, q, k, v)

    baseline = step(w, copy.deepcopy(initial), ids[-2])
    perturbed = step(w, copy.deepcopy(initial), ids[-2], suppress_last)
    change = float(np.max(np.abs(perturbed - baseline)))
    if change <= 1e-3:
        raise AssertionError("The attention override had no material effect on logits")
    return {
        "repo": REPO,
        "revision": REVISION,
        "verified_sha256": {k: v[1] for k, v in ASSETS.items()},
        "numpy": np.__version__,
        "prefix_length": initial.length,
        "steps": len(errors),
        "checked_callbacks": len(calls),
        "max_abs_attention_vs_fp64": worst_attention,
        "max_abs_logits_vs_recomputed_prefix": errors,
        "greedy_agreement": True,
        "cpu_emulated_external_cache_final_logits_identical": True,
        "max_abs_logits_delta_if_last_attention_zeroed": change,
        "passed": True,
        "python": platform.python_version(),
        "tokenizers": version("tokenizers"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the CPU Qwen3 inference self-check.")
    parser.add_argument("--model-dir", type=Path, required=True, help="Local checkpoint directory")
    parser.add_argument("--download", action="store_true", help="Download missing pinned files")
    args = parser.parse_args()
    print(json.dumps(selfcheck(load(args.model_dir, download=args.download)), indent=2))
