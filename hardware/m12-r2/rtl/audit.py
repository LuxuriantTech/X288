"""Quick consistency checks only. This command never invokes a simulator."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
import oracle

ROOT = Path(__file__).resolve().parent
SOURCES = ("m12_chiplet.v","tb_chiplet.sv","oracle.py","verify.py","audit.py")
MUTANTS = {"subtract":"CPU mismatch", "bad_request_parity":"request integrity",
           "ignore_reply_parity":"completion stability"}


def hashes():
    return {f:sha256((ROOT/f).read_text(encoding="ascii").encode("ascii")).hexdigest()
            for f in SOURCES}


def parse_pass(line):
    assert line.startswith("PASS ")
    return {k:int(v) for k,v in re.findall(r"(\w+)=(\d+)", line)}


def check(report, require_synthesis=True):
    if not __debug__:
        raise RuntimeError("Run without -O so validation checks remain enabled")
    payload, expected = oracle.generate()
    assert report["source_sha256_lf"] == hashes()
    assert report["stimulus_sha256"] == sha256(payload).hexdigest()
    assert report["seed"] == oracle.SEED
    assert report["cpu"] == expected
    assert report["mutations_rejected"] == MUTANTS
    assert report["capacity_bytes"] == 144_000_000_000 == 3 * report["group_bytes"]
    assert report["cores"] == 64 and report["groups"] == 3
    runs = report["simulation"]
    assert set(runs) == set(expected)
    assert len(report["pass_log"]) == len(runs)
    for idx, (name,kind,base,beats) in enumerate(oracle.CASES):
        row = runs[name]
        assert parse_pass(report["pass_log"][idx]) == row and row["id"] == idx
        assert all(type(v) is int and v >= 0 for v in row.values())
        assert row["peak"] <= 3
        assert row["parity_faults"] == (1 if kind == 3 else 0)
        assert row["bank_faults"] == (2 if kind == 3 else 0)
        if kind == 0:
            assert (row["reads"],row["writes"],row["replies"],row["stalls"]) == (2,0,0,1)
            continue
        if kind == 4:
            assert row["reads"] == row["writes"] == row["cycles"] == row["peak"] == 0
        elif kind == 3:
            assert row["reads"] == 62 * beats + 3 and row["writes"] == 62
        else:
            assert row["reads"] == 64 * beats and row["writes"] == 64
        assert row["replies"] == row["reads"] + row["writes"]
        if kind in (2,3):
            assert row["stalls"] and row["waits"]
        if kind in (1,2,3):
            assert row["cycles"] >= 2 * ((row["replies"]+2)//3)
    assert expected["ideal"] == expected["stall"]
    assert runs["ideal"]["cycles"] == 22 * 9 * 2 + 1 < runs["stall"]["cycles"]
    assert runs["ideal"]["peak"] == runs["stall"]["peak"] == 3
    assert runs["ideal"]["waits"] == runs["ideal"]["stalls"] == 0
    if require_synthesis:
        synth = report["synthesis"]
        assert synth["instances"] == {"m12_core":64, "m12_group":3}
        assert synth["structural_problems"] == 0
        assert synth["generic_cells"] == sum(synth["primitives"].values())
        assert all(k.startswith("$_") and "LATCH" not in k for k in synth["primitives"])
        sizes = synth["local_primitives"]
        assert all(v > 0 for v in sizes.values())
        assert synth["generic_cells"] == (sizes["m12_chiplet"] + 64 * sizes["m12_core"]
                                           + 3 * sizes["m12_group"])


if __name__ == "__main__":
    report = json.loads((ROOT/"results.json").read_text(encoding="ascii"))
    check(report)
    print("PASS M12 R2 RTL archive, 64 cores, 3 groups, 12 cases, 3 negative controls")
