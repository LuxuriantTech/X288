"""Byte-accurate allocation size for one layer including padding and frozen gains."""

FORMATS = ("fp16", "wire6", "stripe6", "k8v6", "k8v8", "k16v6", "k16v8")
WIDTHS = (512, 204, 204, 236, 268, 360, 392)


def persistent_bytes(name, g, n):
    if name not in FORMATS or any(type(x) is not int or x <= 0 for x in (g, n)):
        raise ValueError("Invalid cache specification")
    scaled = 1 <= FORMATS.index(name) <= 4
    return g * ((n + 15) // 16 * 16 * WIDTHS[FORMATS.index(name)] + (512 if scaled else 0))
