"""X288 single-GPU capacity, payload bandwidth and address-mapping reference."""

import argparse
import csv
from dataclasses import dataclass
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
GB = 10**9
GIB = 1 << 30
BUS_BITS = 2048
EDGE_TBPS = 2
EFFICIENCIES = (60, 75, 90)
CONTEXTS = (8192, 32768, 131072)


@dataclass(frozen=True)
class Variant:
    stacks: int
    capacity: int
    memory: str
    gbps: int
    conditional: bool = False

    @property
    def name(self):
        return f"{self.stacks}x{self.capacity}"

    @property
    def usable(self):
        return self.stacks * self.capacity * GB * 9 // 10

    @property
    def peak(self):
        return Fraction(self.stacks * BUS_BITS * self.gbps, 8000)


VARIANTS = (
    Variant(8, 36, "HBM4", 10),
    Variant(12, 36, "HBM4", 10),
    Variant(12, 48, "HBM4E", 14),
    Variant(20, 48, "HBM4E", 14),
    Variant(20, 64, "HBM4E", 14, True),
)


def geometry(s, c):
    if type(s) is not int or type(c) is not int or s not in (2, 3, 5) or c not in (36, 48, 64):
        raise ValueError("Invalid stacks per quadrant or stack GiB")


def map_address(addr, s, c):
    """Return global stack and byte offset for the binary RTL aperture."""
    geometry(s, c)
    if type(addr) is not int or not 0 <= addr < 4 * s * c * GIB:
        raise ValueError("Unmapped byte address")
    quadrant = (addr >> 21) & 3
    seq = ((addr >> 23) << 13) | ((addr >> 8) & 8191)
    local_line, slot = divmod(seq, s)
    return quadrant * s + slot, (local_line << 8) | (addr & 255)


def inverse_address(stack, local_byte, s, c):
    geometry(s, c)
    if type(stack) is not int or not 0 <= stack < 4 * s:
        raise ValueError("Invalid stack")
    if type(local_byte) is not int or not 0 <= local_byte < c * GIB:
        raise ValueError("Invalid local offset")
    quadrant, slot = divmod(stack, s)
    seq = (local_byte >> 8) * s + slot
    return ((seq >> 13) << 23) | (quadrant << 21) | ((seq & 8191) << 8) | (local_byte & 255)


def mapping(v):
    s, c = v.stacks // 4, v.capacity
    # Each iteration issues one aligned 256-byte transaction. No cache filtering.
    for pattern, stride, count in (
        ("one_2MiB_page", 256, 8192),
        ("balanced_stream", 256, 32768 * s),
        ("slot_alias_in_page", 256 * s, 8192 // s),
        ("page_heads_2MiB", 2 << 20, 4096 * s),
        ("page_heads_8MiB", 8 << 20, 4096 * s),
    ):
        hits = [0] * v.stacks
        for address in range(0, count * stride, stride):
            stack, local = map_address(address, s, c)
            if inverse_address(stack, local, s, c) != address:
                raise ArithmeticError("Address round trip failed")
            hits[stack] += 1
        yield dict(
            variant=v.name, pattern=pattern, stride_bytes=stride, transactions=count,
            active_stacks=sum(h > 0 for h in hits), stack_hits=hits,
            max_over_mean=round(max(hits) * v.stacks / count, 6),
        )


# A read response travels from its HBM home to the requesting quadrant.
TRAFFIC = ("local", "local_75pct", "uniform", "opposite", "home0", "stack0", "one_per_quadrant")


def traffic_shares(pattern, s):
    if pattern not in TRAFFIC:
        raise ValueError("Unknown placement")
    stack_load = [Fraction()] * (4 * s)
    links = {(i, i ^ bit): Fraction() for i in range(4) for bit in (1, 2)}
    remote = Fraction()
    for dest in range(4):
        for home in range(4):
            if pattern in ("local", "one_per_quadrant"):
                share = Fraction(home == dest, 4)
            elif pattern == "local_75pct":
                share = Fraction(9 if home == dest else 1, 48)
            elif pattern == "uniform":
                share = Fraction(1, 16)
            elif pattern == "opposite":
                share = Fraction(home == (dest ^ 3), 4)
            else:
                share = Fraction(home == 0, 4)
            if home != dest:
                remote += share
            width = 1 if pattern in ("stack0", "one_per_quadrant") else s
            for offset in range(width):
                stack_load[home * s + offset] += share / width
            corner = (home & 2) | (dest & 1)
            if home != corner:
                links[home, corner] += share
            if corner != dest:
                links[corner, dest] += share
    return stack_load, links, remote


def rate(v, pattern, efficiency=75):
    loads, edges, remote = traffic_shares(pattern, v.stacks // 4)
    memory = v.peak * efficiency / (100 * v.stacks * max(loads))
    busiest = max(edges.values())
    mesh = EDGE_TBPS / busiest if busiest else None
    limited = min(memory, mesh) if mesh is not None else memory
    bound = "mesh" if limited < memory else "both" if limited == mesh else "HBM"
    return dict(
        variant=v.name, pattern=pattern, efficiency_pct=efficiency,
        remote_pct=float(remote * 100), max_stack_pct=round(float(max(loads) * 100), 6),
        max_edge_pct=round(float(busiest * 100), 6),
        mean_hops=round(float(sum(edges.values())), 6),
        hbm_limit_TBps=float(memory), mesh_limit_TBps=float(mesh) if mesh else None,
        payload_limit_TBps=float(limited), limiting_resource=bound,
        required_edge_TBps_at_hbm_limit=round(float(memory * busiest), 6),
    )


def qwen():
    # Qwen3-8B geometry and mixed storage from X288 v2.5.0 shape.py / engine.py.
    d, ffn, layers, vocab = 4096, 12288, 36, 151936
    matrices = layers * (d * (d + 2048) + d * d + 3 * d * ffn)
    tables = 2 * vocab * d
    norms = layers * (2 * d + 2 * 128) + d
    weights = matrices * 9 // 16 + tables * 65 // 64 + norms * 4
    return "Qwen3-8B", matrices + tables + norms, layers, weights


MODELS = (qwen(), ("405B-like", 405 * GB, 126, 405 * GB * 9 // 16))


def workloads(v):
    local = rate(v, "local")["payload_limit_TBps"]
    uniform = rate(v, "uniform")["payload_limit_TBps"]
    for name, params, layers, w4 in MODELS:
        for mode, weights in (("W4+metadata", w4), ("BF16", 2 * params), ("training_states", 16 * params)):
            training = mode == "training_states"
            for context in ((0,) if training else CONTEXTS):
                kv = context * layers * 2 * 8 * 128 * 2
                total = weights + kv
                slack = v.usable - total
                yield dict(
                    variant=v.name, model=name, mode=mode, parameters=params,
                    context_tokens=context, weight_or_state_bytes=weights, kv_bytes=kv,
                    total_bytes=total, usable_bytes=v.usable, remaining_bytes=slack,
                    within_budget=slack >= 0,
                    kv_sequence_ceiling=max(0, (v.usable - weights) // kv) if kv else None,
                    local_scan_floor_ms=round(total / (local * GB), 6) if kv and slack >= 0 else None,
                    uniform_scan_floor_ms=round(total / (uniform * GB), 6) if kv and slack >= 0 else None,
                )


def variant(v):
    sustainable = v.peak * Fraction(3, 4)
    # Each link carries one-sixth of all off-quadrant traffic when the
    # remote fraction is spread evenly over the three other destinations.
    min_local = max(0, 1 - 6 * EDGE_TBPS / sustainable)
    return dict(
        variant=v.name, technology=v.memory, conditional_density=v.conditional,
        stacks=v.stacks, nominal_GB_per_stack=v.capacity, per_pin_Gbps=v.gbps,
        nominal_GB=v.stacks * v.capacity, budget_GB=v.usable / GB,
        peak_TBps=float(v.peak), local_75_TBps=rate(v, "local")["payload_limit_TBps"],
        uniform_75_TBps=rate(v, "uniform")["payload_limit_TBps"],
        rtl_aperture_bytes=v.stacks * v.capacity * GIB,
        min_local_pct_at_75=round(float(min_local * 100), 6),
    )


def build():
    return dict(
        assumptions=dict(
            status="Analytical scenarios only. No measured performance or parts availability.",
            quadrants=4, stack_bits=BUS_BITS, capacity_reserve_pct=10,
            fit_unit_bytes=GB, rtl_unit_bytes=GIB, rtl_address_bits=41,
            hbm_efficiency_pct=list(EFFICIENCIES), default_efficiency_pct=75,
            mesh="2x2 row-major XY read responses", edge_TBps_per_direction=EDGE_TBPS,
            training_bytes_per_parameter=16, activation_bytes_included=False,
            kv_dtype="BF16", kv_heads=8, kv_head_dim=128, context_tokens=list(CONTEXTS),
            weights_8B="W4 group 32, W8 vocabulary matrices group 128, FP16 scales, FP32 norms",
            weights_405B="Hypothetical dense 405B, W4 group 32 with FP16 scales",
            scan="One full read of stated weights and one BF16 KV sequence, excluding compute",
            layers={name: layers for name, _, layers, _ in MODELS},
        ),
        variants=[variant(v) for v in VARIANTS],
        workloads=[r for v in VARIANTS for r in workloads(v)],
        traffic=[rate(v, p, e) for v in VARIANTS for e in EFFICIENCIES for p in TRAFFIC],
        mapping=[r for v in VARIANTS for r in mapping(v)],
    )


def artifacts():
    result = build()
    yield "results.json", json.dumps(result, indent=2, allow_nan=False) + "\n"
    for table in ("variants", "workloads", "traffic", "mapping"):
        rows = result[table]
        f = StringIO()
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        yield table + ".csv", f.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare all generated files byte for byte")
    args = parser.parse_args()
    for name, text in artifacts():
        path = HERE / name
        data = text.encode("utf-8")
        if args.check:
            if path.read_bytes() != data:
                raise SystemExit("Stale output: " + name)
            print("Verified", name)
        else:
            path.write_bytes(data)
            print("Wrote", name)


if __name__ == "__main__":
    main()
