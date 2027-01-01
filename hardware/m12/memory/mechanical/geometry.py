"""X288 mechanical *reservations* in millimetres. Origin at the PCB centre, +Y north."""

from pathlib import Path
from dataclasses import dataclass, asdict, astuple
from itertools import combinations
import csv
import json

HERE = Path(__file__).resolve().parent
SPECS = {
    "M12": dict(
        count=12, logic=(20, 20), interposer=(70, 70), substrate=(100, 100), plate=(108, 108)
    ),
    "M20": dict(
        count=20, logic=(25, 31), interposer=(84, 96), substrate=(124, 132), plate=(132, 140)
    ),
}


@dataclass(frozen=True)
class Part:
    ref: str
    kind: str
    x: float
    y: float
    bottom: float
    width: float
    depth: float
    height: float
    role: str
    quadrant: int = -1

    def bounds(self):
        return (
            self.x - self.width / 2,
            self.y - self.depth / 2,
            self.bottom,
            self.x + self.width / 2,
            self.y + self.depth / 2,
            self.bottom + self.height,
        )

    def volume(self):
        return self.width * self.depth * self.height


def build(model):
    p = SPECS[model]
    parts = []

    def add(ref, kind, x, y, z, w, d, h, role, q=-1):
        parts.append(Part(ref, kind, x, y, z, w, d, h, role, q))

    add("PCB", "board", 0, 0, 0, 180, 240, 3.2, "Unrouted carrier envelope")
    for sign, side in [(-1, "W"), (1, "E")]:
        for sy, ns in [(1, "N"), (-1, "S")]:
            add(
                "K" + ns + side,
                "clearance",
                82 * sign,
                112 * sy,
                3.2,
                8,
                8,
                9,
                "Mount exclusion volume only",
            )
        add("VR" + side, "power", 76 * sign, 0, 3.2, 16, 126, 11, "Point-of-load power zone")
        add("DC" + side, "power", 36 * sign, 85, 3.2, 64, 16, 10, "Intermediate conversion zone")
        add("LINK" + side, "io", 39 * sign, -84, 3.2, 64, 14, 9, "Scale-up connector zone")
        add("AUX" + side, "io", 55 * sign, -105, 3.2, 28, 14, 7, "Service and clock reserve")
    add("ENTRY", "power", 0, 106, 3.2, 50, 16, 10, "48 V feed reservation")
    add("PROT", "power", -55, 104, 3.2, 36, 18, 8, "Protection and sequencing")
    add("MGT", "io", 55, 104, 3.2, 36, 18, 6, "Management and telemetry")
    add("HOST", "io", 0, -105, 3.2, 70, 16, 9, "PCIe x16 host reservation")
    add("BGA", "mount", 0, 0, 3.2, *p["substrate"], 0.9, "Package standoff envelope")
    add("SUB", "substrate", 0, 0, 4.1, *p["substrate"], 2.6, "Organic substrate allocation")
    add("JOIN", "mount", 0, 0, 6.7, *p["interposer"], 0.2, "Interposer joint allowance")
    add("INT", "interposer", 0, 0, 6.9, *p["interposer"], 0.5, "Interconnect area reservation")
    w, d = p["logic"]
    for q in range(4):
        sx = 1 if q & 1 else -1
        sy = -1 if q & 2 else 1
        hand = "A" if q in (0, 3) else "B"
        add(
            "Q" + str(q),
            "logic",
            sx * (w / 2 + 1),
            sy * (d / 2 + 1),
            7.4,
            w,
            d,
            1,
            "Compute layout " + hand + " with local HBM controllers",
            q,
        )
        slots = [(6.5, d + 8), (19.5, d + 8)]
        slots.extend([(w + 8, y) for y in ([8] if model == "M12" else [6.5, 19.5, 32.5])])
        for k, (x, y) in enumerate(slots):
            add(
                "H%02d" % (q * len(slots) + k),
                "memory",
                sx * x,
                sy * y,
                7.4,
                12,
                12,
                1,
                "HBM stack envelope including its base die",
                q,
            )
    for item in list(parts):
        if item.kind in ("logic", "memory"):
            add(
                "T" + item.ref,
                "interface",
                item.x,
                item.y,
                8.4,
                item.width,
                item.depth,
                0.3,
                "Thermal interface allowance",
                item.quadrant,
            )
    add("PLATE", "cooler", 0, 0, 8.7, *p["plate"], 8, "Cold plate envelope without fittings")
    return parts


def test(model, parts):
    cfg = SPECS[model]
    byname = {p.ref: p for p in parts}
    assert len(byname) == len(parts)
    assert len([p for p in parts if p.kind == "logic"]) == 4
    assert len([p for p in parts if p.kind == "memory"]) == cfg["count"]
    assert all(min(p.width, p.depth, p.height) > 0 for p in parts)
    die = [p for p in parts if p.kind in ("logic", "memory")]
    si = byname["INT"]
    for p in parts:
        assert abs(p.x) + p.width / 2 <= 90 and abs(p.y) + p.depth / 2 <= 120
    for p in die:
        assert abs(p.x) + p.width / 2 <= si.width / 2 - 1
        assert abs(p.y) + p.depth / 2 <= si.depth / 2 - 1
        assert abs(p.bottom - si.bounds()[5]) < 1e-8
        assert abs(byname["T" + p.ref].bounds()[5] - byname["PLATE"].bottom) < 1e-8
    for a, b in combinations(parts, 2):
        u, v = a.bounds(), b.bounds()
        overlap = [min(u[i + 3], v[i + 3]) - max(u[i], v[i]) for i in range(3)]
        assert min(overlap) < 1e-8, (a.ref, b.ref, overlap)
    gap = lambda a, b: max(
        abs(a.x - b.x) - (a.width + b.width) / 2, abs(a.y - b.y) - (a.depth + b.depth) / 2
    )
    minimum = min(gap(a, b) for a, b in combinations(die, 2))
    assert minimum >= 1
    for q in range(4):
        stackids = sorted(int(p.ref[1:]) for p in die if p.kind == "memory" and p.quadrant == q)
        n = cfg["count"] // 4
        assert stackids == list(range(n * q, n * (q + 1)))
    assert min(gap(byname["PLATE"], byname[x]) for x in ("VRW", "VRE")) >= 2
    return dict(
        envelopes=len(parts),
        pairs_checked=len(parts) * (len(parts) - 1) // 2,
        overlapping_volumes=0,
        logic_dies=4,
        hbm_stacks=cfg["count"],
        die_minimum_gap_mm=minimum,
        logic_area_per_die_mm2=cfg["logic"][0] * cfg["logic"][1],
        interposer_rectangle_mm2=si.width * si.depth,
        board_bounds_mm=[180, 240, 16.7],
        substrate_mm=cfg["substrate"],
        plate_to_regulator_gap_mm=gap(byname["PLATE"], byname["VRW"]),
        max_north_or_south_edge_per_PHY_mm=cfg["logic"][0] / 2,
        max_side_edge_per_PHY_mm=cfg["logic"][1] / (cfg["count"] // 4 - 2),
    )


def export():
    results = {}
    for model in SPECS:
        parts = build(model)
        results[model] = test(model, parts)
        with (HERE / (model + "-zones.csv")).open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(asdict(parts[0]).keys())
            writer.writerows(map(astuple, parts))
    (HERE / "geometry.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="ascii", newline="\n"
    )
    return results


if __name__ == "__main__":
    print(export())
