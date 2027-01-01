"""Cycle-stepped M12 Q2 mesh study. Every packet carries one 64-byte payload."""
import argparse
from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from pathlib import Path

SIDE, BYTES, DEPTH = 8, 64, 4
CORES = tuple(f"C{i:02}" for i in range(64))
HBM = tuple(f"H{s}.{i:02}" for s in range(3) for i in range(32))
PORTS = CORES + HBM + ("DX", "DY", "HOST")
MODES = ("concentrated", "striped")
# Q2 package axes, x increasing east and y increasing north.
TAPS = (((6, 0), (4, 5, 6, 7)), ((1, 0), (0, 1, 2, 3)), ((0, 5), (4, 5, 6, 7)))
STAGES = {
    # stage, rounds, read / write line counts per core per round, peer exchanges
    "inference": (("decode", 6, 5, 1, 1),),
    "full_training": (("forward", 3, 3, 1, 1), ("backward", 3, 4, 3, 1),
                      ("gradient_exchange", 3, 1, 1, 4), ("optimizer", 3, 4, 4, 0)),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def groups(port):
    return "cores" if port in CORES else port.split(".")[0]


def placement(mode):
    check(mode in MODES, "Unknown HBM layout")
    loc = {c: (i % SIDE, SIDE-1-i//SIDE) for i, c in enumerate(CORES)}
    loc.update(DX=(7, 3), DY=(3, 7), HOST=(0, 1))
    for k, channel in enumerate(HBM):
        stack, index = divmod(k, 32)
        centre, slots = TAPS[stack]
        site = slots[index//8]
        loc[channel] = centre if mode == "concentrated" else (
            (site, 0) if stack < 2 else (0, site))
    return loc


def trace(stage):
    """Finite producer trace. Ordering and release ticks never depend on the layout."""
    name, rounds, reads, writes, peers = stage
    if name == "all_to_all":
        # Every channel issues one line to every tile, once each.
        return [(r, h, CORES[(17*i+13*r) % 64]) for r in range(64) for i, h in enumerate(HBM)]
    packets = []
    for r in range(rounds):
        start = 16*r
        for i, core in enumerate(CORES):
            base = 17*i + 29*r
            for j in range(reads):
                packets.append((start+j, HBM[(base+31*j) % 96], core))
            for j in range(writes):
                packets.append((start+6+j, core, HBM[(base+37*j+13) % 96]))
            for j in range(peers):
                link = ("DX", "DY")[(i+j+r) % 2]
                packets.extend([(start+3+j, core, link), (start+8+j, link, core)])
        if name in ("decode", "forward"):
            packets.append((start, "HOST", CORES[(r*7) % 64]))
        if name in ("decode", "optimizer"):
            packets.append((start+13, CORES[(r*7+1) % 64], "HOST"))
    return sorted(packets)


def route(a, b):
    x, y = a
    for target, axis in zip(b, ("x", "y")):
        while (x if axis == "x" else y) != target:
            here = x, y
            if axis == "x":
                x += 1 if x < target else -1
            else:
                y += 1 if y < target else -1
            yield here, (x, y)


def topology(mode):
    loc = placement(mode)
    sites = list(loc[c] for c in CORES)
    edges = [(a, b) for a in sites for b in sites if sum(abs(i-j) for i,j in zip(a,b)) == 1]
    # One injection FIFO per endpoint and one input FIFO per directed edge.
    edges_by_id = {e: len(PORTS)+i for i, e in enumerate(edges)}
    sources = {p: i for i, p in enumerate(PORTS)}
    positions = [loc[p] for p in PORTS] + [e[1] for e in edges]
    routes = {}
    for site in sites:
        for i, endpoint in enumerate(PORTS):
            first = next(route(site, loc[endpoint]), None)
            # Negative output ids denote terminal sinks, including remote links.
            routes[site, endpoint] = edges_by_id[first] if first else -1-i
    return loc, edges_by_id, sources, positions, routes


def as_bytes(totals):
    return {p: BYTES*totals[p] for p in PORTS}


def simulate(packets, mode, depth=DEPTH, max_cycles=100000):
    """Sample all heads and credits before each tick. Commit all winners together."""
    check(depth >= 1 and packets, "Require a positive FIFO depth and a nonempty trace")
    loc, edges, source, positions, routes = topology(mode)
    offers = defaultdict(deque)
    expected_in, expected_out, edge_demand = Counter(), Counter(), Counter()
    for seq, (tick, src, dst) in enumerate(packets):
        check(isinstance(tick, int) and tick >= 0 and src in loc and dst in loc and src != dst,
              "Invalid packet")
        check(not offers[src] or packets[offers[src][-1]][0] <= tick, "Nonmonotonic source")
        offers[src].append(seq)
        expected_in[src] += 1
        expected_out[dst] += 1
        edge_demand.update(route(loc[src], loc[dst]))
    released = max(t for t, _, _ in packets)+1
    pending = {source[p]: q for p, q in offers.items()}
    fifos = [deque() for _ in positions]
    rr = defaultdict(int)
    active = set()
    seen = bytearray(len(packets))
    accepted, received, traversed = Counter(), Counter(), Counter()
    high_water = blocked = source_full = arbitration = transfers = 0
    delivered = injected = t = peak = turn_conflicts = 0
    latency = []
    # Each HBM channel is half duplex, alternating on actual read/write contention.
    write_turn = set()
    while delivered < len(packets):
        check(t < max_cycles, f"Drain deadline exceeded at tick {t}")
        requests = defaultdict(list)
        for q in sorted(active):
            seq = fifos[q][0]
            target = routes[positions[q], packets[seq][2]]
            if target >= 0 and len(fifos[target]) == depth:
                blocked += 1
            else:
                requests[target].append(q)
        admissions = []
        for q, stream in pending.items():
            seq = stream[0]
            if packets[seq][0] > t:
                continue
            if len(fifos[q]) == depth:
                source_full += 1
                continue
            sink = -1-q
            if PORTS[q] in HBM and sink in requests:
                turn_conflicts += 1
                if q in write_turn:
                    write_turn.remove(q)
                    continue
                write_turn.add(q)
                del requests[sink]
            admissions.append(q)
        moves = []
        for target, candidates in requests.items():
            cut = rr[target]
            winner = next((q for q in candidates if q >= cut), candidates[0])
            rr[target] = winner+1
            arbitration += len(candidates)-1
            moves.append((winner, target))
        check(t < released or moves or admissions, "No forward progress during drain")
        for q, target in moves:
            seq = fifos[q].popleft()
            if not fifos[q]:
                active.remove(q)
            if target >= 0:
                transfers += 1
                traversed[target] += 1
                fifos[target].append(seq)
                active.add(target)
                high_water = max(high_water, len(fifos[target]))
            else:
                endpoint = PORTS[-1-target]
                tick, _, dst = packets[seq]
                check(endpoint == dst and seen[seq] == 1, "Misdirected or duplicate packet")
                seen[seq] = 2
                received[endpoint] += 1
                delivered += 1
                latency.append(t+1-tick)
        for q in admissions:
            seq = pending[q].popleft()
            if not pending[q]:
                del pending[q]
            check(not seen[seq], "Duplicate injection")
            seen[seq] = 1
            accepted[PORTS[q]] += 1
            injected += 1
            fifos[q].append(seq)
            active.add(q)
            high_water = max(high_water, len(fifos[q]))
        peak = max(peak, injected-delivered)
        check(high_water <= depth, "FIFO overflow")
        check(injected-delivered == sum(len(fifos[q]) for q in active), "Packet conservation failure")
        t += 1
    check(not pending and not active and not any(fifos) and all(v == 2 for v in seen), "Incomplete drain")
    check(expected_in == accepted and expected_out == received, "Endpoint accounting mismatch")
    check(traversed == Counter({edges[e]: n for e,n in edge_demand.items()}), "XY path mismatch")
    latency.sort()
    hottest = max(edge_demand, key=edge_demand.get) if edge_demand else None
    load = edge_demand[hottest] if hottest else 0
    check(load <= t and max(received.values()) <= t and max(accepted.values()) <= t,
          "Impossible link throughput")
    check(all(accepted[h]+received[h] <= t for h in HBM), "Half-duplex channel violation")
    return dict(cycles=t, last_release_tick=released-1, drain_cycles=t-released,
                packets=delivered, ingress_bytes=injected*BYTES, egress_bytes=delivered*BYTES,
                endpoint_ingress=as_bytes(accepted), endpoint_egress=as_bytes(received),
                fifo_count=len(fifos), fifo_peak=high_water, peak_resident_packets=peak,
                fifo_end_packets=0, source_full_ticks=source_full, downstream_full_ticks=blocked,
                arbitration_losses=arbitration, half_duplex_contentions=turn_conflicts,
                hops=transfers, busiest_edge=hottest, busiest_edge_flits=load,
                busiest_edge_utilization=round(load/t, 6),
                p50_ticks=latency[(len(latency)-1)//2], p95_ticks=latency[(95*len(latency)-1)//100],
                max_ticks=latency[-1], trace_sha256=sha256(json.dumps(packets).encode()).hexdigest())


def ledger(stages, direction):
    sums = Counter()
    for stage in stages.values():
        for port, count in stage["endpoint_"+direction].items():
            sums[groups(port)] += count
    return dict(sums)


def evaluate():
    raw_stack = 12.8*2048/8
    raw_die = 3*raw_stack
    rate = 1.6  # Reference GHz for dimensional conversion only.
    report = {
        "scope": "Q2 scaled synthetic packet simulation. No measured silicon rates.",
        "model": dict(payload_bytes=BYTES, depth=DEPTH, channel_count=len(HBM),
                      core_count=len(CORES), directed_edges=224, reference_ghz=rate,
                      per_channel_bytes_per_tick=BYTES, per_stack_raw_GBps=raw_stack,
                      die_raw_GBps=round(raw_die, 4), core_sink_ceiling_GBps=64*BYTES*rate,
                      endpoint_sites={mode: placement(mode) for mode in MODES}),
        "workloads": {},
    }
    for name, sequence in {"read_calibration": (("all_to_all", 64, 1, 0, 0),), **STAGES}.items():
        runs = {}
        traces = {stage[0]: trace(stage) for stage in sequence}
        for mode in MODES:
            stages = {label: simulate(packets, mode) for label, packets in traces.items()}
            ingress, egress = ledger(stages, "ingress"), ledger(stages, "egress")
            cycles = sum(s["cycles"] for s in stages.values())
            hbm_bytes = sum(ingress[h]+egress[h] for h in ("H0", "H1", "H2"))
            check(sum(ingress.values()) == sum(egress.values()), "Byte conservation error")
            runs[mode] = dict(cycles=cycles, ingress_bytes=sum(ingress.values()),
                              egress_bytes=sum(egress.values()), ingress_by_group=ingress,
                              egress_by_group=egress, hbm_bytes=hbm_bytes,
                              hbm_bytes_per_tick=round(hbm_bytes/cycles, 6),
                              equivalent_hbm_GBps=round(hbm_bytes*rate/cycles, 6),
                              raw_hbm_fraction=round(hbm_bytes*rate/cycles/raw_die, 8),
                              stages=stages)
        a, b = [runs[m] for m in MODES]
        for label in traces:
            for field in ("trace_sha256", "endpoint_ingress", "endpoint_egress", "fifo_count"):
                check(a["stages"][label][field] == b["stages"][label][field], "Unequal trials")
        runs["cycle_reduction_percent"] = round(100*(a["cycles"]-b["cycles"])/a["cycles"], 4)
        report["workloads"][name] = runs
    return report



def diagram(report):
    """Draw logical router sites and the measured busiest calibration edge."""
    s = ['<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="624" viewBox="0 0 1160 624">',
         '<title>Q2 HBM attachment and peak directed load, 6,144 read packets</title>',
         '<rect width="1160" height="624" fill="white"/>',
         '<g font-family="Arial, Helvetica, sans-serif" fill="#111">']

    def label(x, y, value, size=14, anchor="start", bold=400):
        s.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
                 f'font-weight="{bold}">{value}</text>')

    def line(x1, y1, x2, y2, width=1, color="#aaa"):
        s.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
                 f'stroke="{color}" stroke-width="{width}"/>')

    label(34, 36, "Q2    /    Where HBM reads compete", 24, bold=700)
    label(1126, 35, "96 channels   ×   64 tiles   ×   64 bytes", 16, "end")
    line(34, 56, 1126, 56, 2, "#111")
    line(580, 76, 580, 565)
    for index, mode in enumerate(MODES):
        x0 = 155+568*index
        run = report["workloads"]["read_calibration"][mode]
        phase = run["stages"]["all_to_all"]
        a, b = phase["busiest_edge"]
        label(x0-104, 96, "One tap per stack" if not index else "Four taps per stack", 21, bold=700)
        label(x0+375, 96, f'{run["cycles"]:,} ticks', 18, "end", 700)

        def xy(site):
            x, y = site
            return x0+43*x, 162+43*(7-y)

        for i in range(8):
            line(*xy((0, i)), *xy((7, i)))
            line(*xy((i, 0)), *xy((i, 7)))
        for (x, y) in (xy((i, j)) for i in range(8) for j in range(8)):
            s.append(f'<circle cx="{x}" cy="{y}" r="5" stroke="#111" fill="white" stroke-width="1.5"/>')
        loc = report["model"]["endpoint_sites"][mode]
        for port in ("DX", "DY", "HOST"):
            x, y = xy(loc[port])
            dx, dy, align = {"DX": (21, 5, "start"), "DY": (0, -21, "middle"),
                             "HOST": (-20, 5, "end")}[port]
            label(x+dx, y+dy, port, 14, align)
        for h in range(3):
            taps = {loc[p] for p in HBM if p.startswith(f"H{h}.")}
            for site in sorted(taps):
                x, y = xy(site)
                s.append(f'<rect x="{x-7}" y="{y-7}" width="14" height="14" fill="#111"/>')
                label(x if h < 2 else x-20, y+30 if h < 2 else y+5, f"H{h}", 14,
                      "middle" if h < 2 else "end", 700)
        x, y = xy(a)
        sign = 1 if b[0] > a[0] else -1
        check(a[1] == b[1], "Diagram expects a horizontal calibration bottleneck")
        line(x+sign*7, y, x+sign*22, y, 5, "#111")
        s.append(f'<path d="M {x+sign*20} {y-8} l {sign*13} 8 l {-sign*13} 8 Z"/>')
        label(x0-104, 532, f'Peak edge    {a} to {b}', 16, bold=700)
        label(x0-104, 558, f'{phase["busiest_edge_flits"]:,} transfers in {run["cycles"]:,} ticks'
              f'     /     {phase["busiest_edge_utilization"]:.1%} busy', 16)
    line(34, 578, 1126, 578)
    label(34, 605, "Squares mark HBM taps. Arrows mark the busiest direction. The southwest router is (0, 0).", 14)
    label(1126, 605, "Synthetic read traffic   /   logical sites", 14, "end")
    return "\n".join(s+["</g></svg>", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare regenerated results in memory")
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("results.json"))
    args = parser.parse_args()
    report = evaluate()
    encoded = (json.dumps(report, indent=2, sort_keys=True)+"\n").encode()
    drawing = diagram(report).encode()
    svg_file = args.out.with_suffix(".svg")
    check(svg_file != args.out, "Choose a JSON file for --out")
    if args.check:
        if args.out.read_bytes() != encoded or svg_file.read_bytes() != drawing:
            parser.exit(1, "Saved network report differs from replay.\n")
    else:
        args.out.write_bytes(encoded)
        svg_file.write_bytes(drawing)
    for name, runs in report["workloads"].items():
        print(name, *(f'{mode}={runs[mode]["cycles"]}' for mode in MODES),
              f'reduction={runs["cycle_reduction_percent"]}%')


if __name__ == "__main__":
    main()
