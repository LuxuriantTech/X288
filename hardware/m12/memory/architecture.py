"""X288 design arithmetic and constructive memory placement experiment. No performance measurements."""

import sys
import json
from pathlib import Path
from collections import Counter
import math
from model.memory import VARIANTS, map_address, inverse_address
from mechanical.geometry import SPECS

ROOT = Path(__file__).resolve().parent
PAGE = 2**21
STRIPE = 256
LINK = 2  # Decimal TB/s per directed mesh edge, an assumption.
PAGES = 64
CLOCK = 1.8  # Only a sensitivity point, in GHz.
CHANNELS = 32
SLICE_BEAT = 128


def route(src, dst):
    if (src ^ dst) & 1:
        yield (src, src ^ 1)
        src ^= 1
    if src != dst:
        yield (src, dst)


def place(v, colored):
    """Four streams. Each reads 64 pages. Count every 256-byte stripe exactly by periods."""
    pages = set()
    edges = Counter()
    stacks = Counter()
    local = 0
    s = v.stacks // 4
    for reader in range(4):
        for i in range(PAGES):
            f = 4 * i + reader if colored else reader * PAGES + i
            assert f not in pages
            pages.add(f)
            home = f % 4
            if home == reader:
                local += PAGE
            for edge in route(reader, home):
                edges[edge] += PAGE
            # The period is s in the stack mapper. Include the incomplete last period.
            for k in range(s):
                addr = f * PAGE + STRIPE * k
                stack, offset = map_address(addr, s, v.capacity)
                assert inverse_address(stack, offset, s, v.capacity) == addr
                assert stack // s == home
                count = (PAGE // STRIPE - 1 - k) // s + 1
                last = f * PAGE + (k + (count - 1) * s) * STRIPE
                assert map_address(last, s, v.capacity) == (stack, offset + STRIPE * (count - 1))
                stacks[stack] += count * STRIPE
    total = 4 * PAGES * PAGE
    assert pages == set(range(4 * PAGES)) and sum(stacks.values()) == total
    assert set(stacks) == set(range(v.stacks))
    mesh = LINK * total / max(edges.values()) if edges else None
    hbm = float(v.peak) / v.stacks * 0.75 * total / max(stacks.values())
    ceiling = min(mesh, hbm) if edges else hbm
    return dict(
        local_fraction=local / total,
        payload_bytes=total,
        hop_bytes=sum(edges.values()),
        edge_bytes={str(a) + ">" + str(b): edges[a, b] for a, b in sorted(edges)},
        stack_bytes=[stacks[i] for i in range(v.stacks)],
        payload_bound_TBps=round(ceiling, 6),
    )


def build():
    data = dict(clock_scenario_GHz=CLOCK, carrier_mm=[180, 240], designs={}, variants={})
    for name, p in SPECS.items():
        small = name == "M12"
        clusters = 8 if small else 12
        cores = 4 * clusters * 8
        slices = 64
        memory_bytes = cores * 384 * 1024 + 4 * slices * (512 if small else 1024) * 1024
        data["designs"][name] = dict(
            dies=4,
            clusters_per_die=clusters,
            cores_per_cluster=8,
            cores=cores,
            warp_threads=32,
            schedulers_per_core=4,
            fp32_lanes=128 * cores,
            matrix_pipes=2 * cores,
            bf16_mac_slots_per_tick=cores * 2 * 16 * 16 * 4,
            registers_MiB=cores // 4,
            shared_MiB=cores // 8,
            L2_MiB=128 if small else 256,
            selected_SRAM_MiB=memory_bytes // (1 << 20),
            L2_slices_per_die=slices,
            L2_read_ceiling_TBps=4 * slices * SLICE_BEAT * CLOCK / 1000,
            target_area_per_die_mm2=math.prod(p["logic"]),
            data_signals_per_die=(p["count"] // 4) * 2048,
            channel_count=p["count"] * CHANNELS,
            mean_area_per_core_including_uncore_mm2=round(math.prod(p["logic"]) * 4 / cores, 3),
        )
    for v in VARIANTS:
        direct = place(v, True)
        naive = place(v, False)
        assert direct["stack_bytes"] == naive["stack_bytes"]
        assert direct["local_fraction"] == 1 and naive["local_fraction"] == 0.25
        assert naive["hop_bytes"] == naive["payload_bytes"] and direct["hop_bytes"] == 0
        data["variants"][v.name] = dict(
            physical_stack_count=v.stacks,
            assumed_signal_rate_Gbps=v.gbps,
            raw_pin_TBps=float(v.peak),
            pin_TBps_at_12_8=round(v.stacks * 2048 * 12.8 / 8000, 4) if v.gbps == 14 else None,
            sensitivity_W_at_full_pin_load={
                str(pj): round(float(v.peak) * 8 * pj, 3) for pj in (0.5, 1, 2)
            },
            assembly_survival_if_99pct_per_stack=round(0.99**v.stacks, 5),
            contiguous=naive,
            home_placed=direct,
        )
    return data


if __name__ == "__main__":
    path = ROOT / "docs" / "architecture.json"
    d = build()
    if "--check" in sys.argv:
        assert json.loads(path.read_bytes()) == d
    else:
        path.write_text(json.dumps(d, indent=2) + "\n", encoding="ascii", newline="\n")
    for k, row in d["variants"].items():
        print(k, row["contiguous"]["payload_bound_TBps"], row["home_placed"]["payload_bound_TBps"])
