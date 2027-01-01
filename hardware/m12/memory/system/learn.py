"""Co-simulate a four-output integer linear fit with the live Icarus RTL."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

if __package__:
    from .run import HERE, RTL, MIB, lanes, pack, physical, fields
else:
    from run import HERE, RTL, MIB, lanes, pack, physical, fields

TRAIN = ((1, 1, 1, 1), (1, -1, 1, -1), (1, 1, -1, -1), (1, -1, -1, 1))
TEST = ((2, 0, -1, 1), (-1, 3, 0, 1), (0, 1, 2, -2), (1, 0, 1, 0))
TEACHER = ((20, -12, 8, 4), (-16, 28, 12, -8), (8, 4, -32, 20), (-24, 16, 12, 32))
EPOCHS = 6


def predict(matrix, x):
    return [sum(a*b for a, b in zip(row, x)) for row in matrix]


def gradient(errors, x):
    # Quantize (prediction - target) * x / 8, rounding nonzero magnitudes up.
    return [[((abs(e) + 7) // 8) * (1 if e >= 0 else -1) * a for a in x] for e in errors]


def oracle_step(matrix, x):
    # Independent reference, direct row-wise projection with integer rounding.
    out = []
    for w, teacher in zip(matrix, TEACHER):
        miss = sum((t - a) * feature for t, a, feature in zip(teacher, w, x))
        gain = -((-miss) // 8) if miss > 0 else miss // 8
        out.append([max(-32768, min(32767, a + gain*b)) for a, b in zip(w, x)])
    return out


def send(proc, op, data):
    proc.stdin.write(str(op) + " " + " ".join(f"{word:016x}" for word in data) + "\n")
    proc.stdin.flush()
    reply = proc.stdout.readline().strip().split()
    if not reply or reply[0] != ("DOT", "WEIGHTS", "TOTAL")[op]:
        raise RuntimeError(f"RTL co-simulation failed: {reply}")
    return reply[1:]


def simulate(proc):
    weights = [[0] * 4 for _ in range(4)]
    training, test, online = [], [], []
    dot_count = update_count = 0

    def forward(x):
        nonlocal dot_count
        result = [int.from_bytes(bytes.fromhex(word), "big", signed=True)
                  for word in send(proc, 0, [pack(x)]*4)]
        if result != predict(weights, x):
            raise ValueError(f"RTL and CPU predictions differ at input {x}")
        dot_count += 4
        return [v - y for v, y in zip(result, predict(TEACHER, x))]

    def score(data):
        return sum(error*error for x in data for error in forward(x))

    for epoch in range(EPOCHS + 1):
        training.append(score(TRAIN))
        test.append(score(TEST))
        if epoch == EPOCHS:
            break
        for x in TRAIN:
            errors = forward(x)
            online.append(sum(e*e for e in errors))
            inputs = [pack(row) for row in gradient(errors, x)]
            actual = [lanes(int(word, 16)) for word in send(proc, 1, inputs)]
            weights = oracle_step(weights, x)
            if actual != weights:
                raise ValueError(f"RTL and CPU weights differ after epoch {epoch}, sample {x}")
            update_count += 4
    stats = list(map(int, send(proc, 2, [0]*4)))
    if proc.wait(timeout=10) != 0:
        raise RuntimeError("vvp execution failed")
    commands, cycles, reads, writes, contested = stats
    if (commands != dot_count + update_count or reads != 2*commands or writes != commands
            or not contested or weights != [list(t) for t in TEACHER]
            or training[-1] or test[-1]):
        raise ValueError("learning or memory accounting failed")
    return dict(training_sse=training, heldout_sse=test, online_sse=online, final_rows=weights,
                dot_commands=dot_count, update_commands=update_count, descriptors=commands,
                reads=reads, writes=writes, contested_grants=contested, cycles=cycles)


def run(folder, s, c):
    limit = (4*s*c) << 30
    lines = []
    for q in range(4):
        for role in range(3):
            address = limit - 8*MIB + q*2*MIB + 256*role
            lines.append(fields((address, 41), (physical(address, s, c), 41)))
    (folder / "cells.hex").write_text("\n".join(lines)+"\n", encoding="ascii")
    (folder / "layout.svh").write_text(f"localparam integer S={s}, C={c};\n", encoding="ascii")
    subprocess.run(["iverilog", "-g2012", "-Wall", "-s", "tb_learn", "-o", "sim",
                    RTL/"x288_hbm_map.sv", RTL/"x288_vector.sv",
                    HERE/"x288_cluster.sv", HERE/"tb_learn.sv"], cwd=folder, check=True, timeout=30)
    with subprocess.Popen(["vvp", "-i", "sim"], cwd=folder, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, bufsize=1) as proc:
        try:
            stats = simulate(proc)
        finally:
            if proc.poll() is None:
                proc.kill()
    return dict(stacks_per_quadrant=s, gib_per_stack=c, capacity_gib=4*s*c, **stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--scratch", type=Path)
    args = parser.parse_args()
    evidence = dict(schema="x288-linear-fit-v1", epochs=EPOCHS, training_inputs=TRAIN,
                    heldout_inputs=TEST, teacher_rows=TEACHER, variants=[])
    if args.scratch:
        args.scratch.mkdir(parents=True, exist_ok=True)
    for s, c in ((3, 48), (5, 64)):
        with tempfile.TemporaryDirectory(dir=args.scratch) as work:
            evidence["variants"].append(run(Path(work), s, c))
    text = json.dumps(evidence, indent=2)
    if args.check and json.loads(args.check.read_text(encoding="utf-8")) != json.loads(text):
        raise ValueError("learning trace differs from recorded evidence")
    if args.out:
        args.out.write_text(text+"\n", encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
