"""Stream a 64 by 1024 by 10 network through one continuous M12 R5 instance."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from random import Random
from struct import pack, unpack
import argparse, gzip, json, os, subprocess, sys, tempfile

P = Path(__file__).resolve().parent
sys.path.insert(0, str(P.parent / "tests"))
from campaign import infer, need, SOURCES

BATCH, WIDTH, TILE, CLASSES = 15, 1024, 32, 10
X, W, H, V, S = 0, 976, 3056, 3536, 3856


def digest(b):
    return sha256(b).hexdigest()


def check_json(file, data, write):
    path = P / file
    raw = (json.dumps(data, sort_keys=True, separators=(",", ":"), indent=None if file == "fit.json" else 2) + "\n").encode()
    if write:
        path.write_bytes(raw)
    else:
        need(raw == path.read_bytes(), "changed " + file)


def features(pixels):
    return tuple(p - 4 for p in pixels) + (1,)


def hidden():
    rng = Random(5288)
    return [tuple(2*rng.randrange(2)-1 for _ in range(64)) + (rng.randint(-16, 16),)
            for _ in range(WIDTH)]


def bits(x):
    return unpack("<I", pack("<f", x))[0]


def f32(x):
    return unpack("<f", pack("<f", x))[0]


@lru_cache(maxsize=16384)
def round_operand(x):
    u = bits(x)
    return unpack("<f", pack("<I", (u + 32767 + ((u >> 16) & 1)) & 0xffff0000))[0]


def descriptor(a, b, d, n, flags):
    return a | b << 12 | d << 24 | n << 48 | 1 << 56 | 1 << 64 | flags << 72


def program():
    weights = json.loads((P / "fit.json").read_bytes())
    first, second = hidden(), weights["output"]
    samples = infer.dataset(infer.TEST)[:BATCH]
    x = [features(p) for p, _ in samples]
    score = [[float(v[-1]) for v in second] for _ in x]
    tiles = []
    for start in range(0, WIDTH, TILE):
        image = {}
        def block(address, rows):
            for i, value in enumerate(v for row in rows for v in row):
                need(0 <= address+i < 4096 and address+i not in image, "overlap")
                image[address+i] = bits(value)
        if start == 0:
            block(X, x)
            block(S, score)
        w = first[start:start+TILE]
        v = [row[start:start+TILE] for row in second]
        block(W, w)
        block(V, v)
        jobs, expected = [], {}
        activations = []
        for i, row in enumerate(x):
            z = []
            for j, k in enumerate(w):
                addr = H + i*TILE + j
                h = max(0, sum(a*b for a, b in zip(row, k, strict=True)))
                jobs.append((descriptor(X+65*i, W+65*j, addr, 65, 8), 0))
                expected[addr] = bits(h)
                z.append(round_operand(h))
            activations.append(z)
        jobs[-1] = jobs[-1][0], 1
        for i, z in enumerate(activations):
            for j, row in enumerate(v):
                addr = S + i*CLASSES + j
                for a, b in zip(z, row, strict=True):
                    score[i][j] = f32(score[i][j] + a * round_operand(b))
                jobs.append((descriptor(H+TILE*i, V+TILE*j, addr, TILE, 2), 0))
                expected[addr] = bits(score[i][j])
        jobs[-1] = jobs[-1][0], 1
        need(image.keys().isdisjoint(expected.keys() - (set(range(S, S+BATCH*CLASSES)) if start == 0 else set())), "preload")
        need(len(expected) == len(jobs) == 630, "tile shape")
        tiles.append((image, jobs, expected))
    need([list(map(bits, row)) for row in score] == weights["cpu"]["first_logits"], "independent CPU check")
    return tiles, score, [label for _, label in samples]


def drive(tiles):
    result = [str(len(tiles))]
    for image, jobs, _ in tiles:
        result.append(f"{len(image)} {len(jobs)}")
        result.extend(f"{a} {v:08x}" for a, v in sorted(image.items()))
        result.extend(f"{cmd:020x} {end}" for cmd, end in jobs)
    return ("\n".join(result) + "\n").encode()



def simulate(stimulus, mapping, out, pipeline):
    out.mkdir(exist_ok=True, parents=True)
    (out/"drive.txt").write_bytes(stimulus)
    subprocess.run(["iverilog", "-g2012", "-s", "tb_stream", "-P", "tb_stream.HASH="+str(mapping),
                    "-P", "tb_stream.PIPE="+str(pipeline), "-DFUNCTIONAL", "-o", "stream.vvp", *SOURCES, P/"tb_stream.sv"], cwd=out, check=True)
    result = subprocess.run(["vvp", "stream.vvp"], cwd=out, timeout=3600, check=True,
                            stdout=subprocess.PIPE, text=True)
    need("PASS " in result.stdout, "tile simulation")
    return (out/"trace.txt").read_bytes().replace(b"\r\n", b"\n")


def validate(tiles, score, labels, raw, mapping, pipeline=0):
    entries = iter(raw.decode().splitlines())
    elapsed = 0
    compute, writes = [], []
    for k, (image, jobs, expected) in enumerate(tiles):
        ports, banks = set(), set()
        seen = set()
        prev = -1
        for _ in jobs:
            tag, cyc, port, address, data = next(entries).split()
            cyc, port, address = map(int, (cyc, port, address))
            bank = (address ^ (address >> 3 if mapping else 0)) & 7
            need(cyc >= prev and 0 <= port < 8 and (cyc, port) not in ports and
                 (cyc, bank) not in banks, "impossible concurrent writes")
            need(tag == "W" and address not in seen and expected[address] == int(data,16),
                 "tile write mismatch")
            need((address < S) == (len(seen) < BATCH*TILE), "crossed barrier")
            ports.add((cyc, port))
            banks.add((cyc, bank))
            seen.add(address)
            prev = cyc
        end, block, n, duration, final = next(entries).split()
        elapsed += (len(image)+1 if pipeline else 2*len(image)) + int(duration)
        need(end == "T" and [int(block), int(n), int(final)] == [k, len(image), elapsed] and
             int(duration) > prev and expected.keys() == seen, "incomplete tile")
        compute.append(int(duration))
        writes.append(len(image))
    for a in range(S, S+BATCH*CLASSES):
        tag, addr, result = next(entries).split()
        need(tag == "H" and int(addr) == a and int(result,16) == tiles[-1][2][a], "final SRAM contents")
    elapsed += (BATCH*CLASSES+1 if pipeline else 2*BATCH*CLASSES)
    need(next(entries) == f"Z {elapsed}" and next(entries,None) is None, "cycle total")
    predictions = [row.index(max(row)) for row in score]
    need(all(row.count(max(row)) == 1 for row in score), "tied winner")
    return dict(correct=sum(a==b for a,b in zip(labels,predictions,strict=True)),
                labels=labels, predictions=predictions, tile_execution=compute,
                writes=sum(writes), readbacks=BATCH*CLASSES, operations=len(tiles)*len(tiles[0][1]),
                bf16_terms=BATCH*WIDTH*(65+CLASSES), execution=sum(compute), total=elapsed,
                transfers=elapsed-sum(compute), trace_sha256=digest(raw))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--record", choices=("low", "xor", "low_burst", "xor_burst"))
    parser.add_argument("--summarize", action="store_true")
    args = parser.parse_args()
    tiles, score, labels = program()
    stimulus = drive(tiles)
    data = {"stimulus_sha256": digest(stimulus)}
    for variant, name in enumerate(("low", "xor", "low_burst", "xor_burst")):
        pipeline, number = divmod(variant, 2)
        path = P / (name+".txt.gz")
        if args.record and args.record != name:
            continue
        if args.record or args.full:
            with tempfile.TemporaryDirectory(prefix="stream_"+name+"_") as temp:
                raw = simulate(stimulus, number, Path(temp), pipeline)
        else:
            raw = gzip.decompress(path.read_bytes())
        data[name] = validate(tiles, score, labels, raw, number, pipeline)
        if args.record:
            path.write_bytes(gzip.compress(raw, compresslevel=7, mtime=0))
        else:
            need(raw == gzip.decompress(path.read_bytes()), "stream trace drift")
        print(name, "verified", data[name]["operations"], "writes and",
              data[name]["total"], "clocks including all memory transfers", flush=True)
    if not args.record:
        for mapping in ("low","xor"):
            a, b = data[mapping], data[mapping+"_burst"]
            need(a["tile_execution"] == b["tile_execution"], "computation changed in burst mode")
            need(a["total"] - b["total"] == 78042, "transfer savings")
        check_json("results.json", data, args.summarize)


if __name__ == "__main__":
    main()
