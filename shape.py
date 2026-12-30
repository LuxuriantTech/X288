"""One model per process. Geometry is compiled into both the kernels and the allocator."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Shape:
    hidden: int
    ffn: int
    heads: int
    layers: int
    tied: bool


PROFILES = {
    "0.6B": Shape(1024, 3072, 16, 28, True),
    "1.7B": Shape(2048, 6144, 16, 28, True),
    "4B": Shape(2560, 9728, 32, 36, True),
    "8B": Shape(4096, 12288, 32, 36, False),
}
SIZE = os.environ.get("X288_SIZE", "0.6B")
if SIZE not in PROFILES:
    raise ValueError("Invalid X288_SIZE")
S = PROFILES[SIZE]
D, FF, HEADS, LAYERS = S.hidden, S.ffn, S.heads, S.layers
Q = HEADS * 128
PAIR = max(FF * 2, Q + 2048)
CUDA_DEFINES = f"#define WIDTH_D {D}\n#define WIDTH_FF {FF}\n#define QUERY_HEADS {HEADS}\n".encode()


def validate(cfg):
    expected = dict(
        model_type="qwen3",
        hidden_size=D,
        intermediate_size=FF,
        num_attention_heads=HEADS,
        num_hidden_layers=LAYERS,
        num_key_value_heads=8,
        head_dim=128,
        vocab_size=151936,
        rope_theta=1000000,
        rms_norm_eps=1e-6,
        tie_word_embeddings=S.tied,
        hidden_act="silu",
    )
    if any(cfg.get(k) != v for k, v in expected.items()):
        raise ValueError(f"Checkpoint does not match the compiled {SIZE} profile")
