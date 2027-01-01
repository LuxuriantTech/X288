"""Generate a local explorer and CSV from validated R7 records. No runtime network calls."""
import csv
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
from model import block

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT/name).read_bytes())


def outputs():
    capture = read("block/results.json")
    frames = capture["frames"]
    pairs = read("block/pairs.json")["tests"]
    data = {"frames": frames[:6], "pairs": pairs, "inputs": {}}
    for seed in block.SEEDS:
        stages = block.forward(block.inputs(seed))
        key = str(seed)+"/original"
        for name, values in stages.items():
            raw = struct.pack(f"<{len(values)}h", *values)
            if hashlib.sha256(raw).hexdigest() != capture["stage_sha256"][key][name]:
                raise ValueError(f"{key} {name} differs from RTL record")
        checks = [f for f in frames if f["fixture"] == key]
        if len({f["output_sha256"] for f in checks}) != 1:
            raise ValueError("Inconsistent output")
        data["inputs"][seed] = dict(prob=stages["prob"], y=stages["y"], digest=checks[0]["output_sha256"])
    template = (ROOT/"viewer.html.in").read_text(encoding="utf-8")
    page = template.replace("@@DATA@@", json.dumps(data, separators=(",", ":")))
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["bench", "fixture", "profile", "cycles", "input_words", "output_words",
                     "dot2_beats_per_core", "fault", "wire_sha256"])
    for f in frames:
        c = f["counters"]
        writer.writerow(["single", f["fixture"], f["profile"], c["cycles"], f["words"], 64,
                         c["pair_beats"], 0, f["output_sha256"]])
    for f in pairs:
        c = f["counters"]
        writer.writerow(["reuse", "4711+288" if f["name"] == "recovery" else "288+1207", f["name"],
                         c["cycles"], c["ingress"], c["egress"], c["pair_beats"], c["fault"], f["wire_sha256"]])
    return {"Explore-M12-R7.html": page.encode(), "X288-M12-R7-cycles.csv": table.getvalue().encode()}


if __name__ == "__main__":
    for name, data in outputs().items():
        if "--check" in sys.argv:
            if (ROOT/name).read_bytes() != data:
                raise ValueError("Stale export "+name)
        else:
            (ROOT/name).write_bytes(data)
        print(name, len(data), "bytes")
