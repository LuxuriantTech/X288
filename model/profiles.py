"""Read the pinned sharded Qwen3 checkpoints, one tensor at a time."""

from pathlib import Path
import hashlib, json
from shape import SIZE, D, Q, FF, LAYERS, validate
from model import qwen

PROFILES = json.loads(Path(__file__).with_suffix(".json").read_bytes())


def verify(path, size, digest):
    if path.stat().st_size != size:
        raise ValueError(f"Incorrect size for {path.name}")
    with path.open("rb") as fp:
        if hashlib.file_digest(fp, "sha256").hexdigest() != digest:
            raise ValueError(f"Incorrect SHA-256 for {path.name}")


class Sharded:
    def __init__(self, path):
        from tokenizers import Tokenizer

        self.root = Path(path)
        spec = PROFILES[SIZE]
        for name, (size, digest) in spec["files"].items():
            verify(self.root / name, size, digest)
        self.revision = spec["revision"]
        self.config = json.loads((self.root / "config.json").read_bytes())
        validate(self.config)
        self.tokenizer = Tokenizer.from_file(str(self.root / "tokenizer.json"))
        self.index = {}
        for file in spec["files"]:
            if not file.endswith(".safetensors"):
                continue
            with (self.root / file).open("rb") as f:
                length = int.from_bytes(f.read(8), "little")
                if not 0 < length < 16 << 20:
                    raise ValueError("Header size")
                header = json.loads(f.read(length))
            for key, desc in header.items():
                if key == "__metadata__":
                    continue
                if key in self.index or desc["dtype"] != "BF16":
                    raise ValueError("Unexpected tensor type or duplicate")
                self.index[key] = (file, 8 + length, desc)
        self.norm = self.get("model.norm.weight", (D,))

    def get(self, name, dims):
        import numpy as np

        file, base, desc = self.index[name]
        a, b = desc["data_offsets"]
        if tuple(desc["shape"]) != dims or b - a != 2 * int(np.prod(dims)):
            raise ValueError(f"Unexpected shape of {name}")
        src = np.memmap(self.root / file, mode="r", offset=base + a, shape=dims, dtype="<u2")
        bits = np.array(src, dtype="<u4")
        bits <<= 16
        return bits.view("<f4")

    @property
    def embedding(self):
        return self.get("model.embed_tokens.weight", (qwen.VOCAB, D))

    @property
    def output(self):
        return self.get("lm_head.weight", (qwen.VOCAB, D))

    @property
    def layers(self):
        # The GPU consumes this generator exactly once during weight upload.
        for i in range(LAYERS):
            prefix = f"model.layers.{i}."

            def tensor(name, dims):
                return self.get(prefix + name + ".weight", dims)

            dims = {
                "input_layernorm": (D,),
                "post_attention_layernorm": (D,),
                "self_attn.q_norm": (128,),
                "self_attn.k_norm": (128,),
                "self_attn.q_proj": (Q, D),
                "self_attn.k_proj": (1024, D),
                "self_attn.v_proj": (1024, D),
                "self_attn.o_proj": (D, Q),
                "mlp.gate_proj": (FF, D),
                "mlp.up_proj": (FF, D),
                "mlp.down_proj": (D, FF),
            }
            yield {name: tensor(name, d) for name, d in dims.items()}


def load(path):
    if SIZE == "0.6B":
        data = qwen.load(path)
        data.revision = qwen.REVISION
        return data
    return Sharded(path)
