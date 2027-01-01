"""Archive, RTL and zero-delay gate replay of the R3 dot tile."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from jobs import cases

ROOT = Path(__file__).resolve().parent
RTL = ("../core/m12_bf16_mac.v", "../core/m12_core.v", "m12_tile.v")
SOURCES = (*RTL, "../core/oracle.py", "jobs.py", "tb_tile.sv", "audit.py")
MUTATIONS = {
    "repeat_low_half": ("{32'd0,pairs[63:32]}", "pairs", "offer mismatch"),
    "reverse_bf16_pairs": ("pairs <= rsp_rdata;", "pairs <= {rsp_rdata[31:0],rsp_rdata[63:32]};",
                           "offer mismatch"),
    "cross_int8_pairs": ("{pairs[23:16],pairs[7:0]}", "{pairs[7:0],pairs[23:16]}", "offer mismatch"),
    "wrong_store_word": ("index <= 31;", "index <= 30;", "offer mismatch"),
    "drop_response_parity": ("rsp_parity != ^{addr_parity,rsp_error,rsp_rdata}", "1'b0",
                            "unexpected traffic"),
    "ignore_response_error": ("rsp_error ||", "1'b0 ||", "unexpected traffic"),
    "omit_write_bit": ("^{store,row,index,answer}", "^{row,index,answer}", "request parity"),
    "ignore_stall": ("SEND: if (req_ready)", "SEND: if (1'b1)", "offer mismatch"),
    "drop_inexact": ("flags <= flags | code;", "flags <= code;", "completion mismatch"),
    "allow_misaligned": ("(|cmd_base[7:0])", "1'b0", "unexpected traffic"),
    "allow_empty": ("!cmd_beats ||", "1'b0 ||", "unexpected traffic"),
    "ignore_upper_limit": ("cmd_base>36'd47999999744", "1'b0", "unexpected traffic"),
}
FIRST_JOB = dict(zip(MUTATIONS, (1, 3, 6, 1, 15, 17, 1, 3, 3, 8, 9, 10), strict=True))


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def reference():
    data, jobs = cases()
    hashes = {s: digest((ROOT/s).read_text(encoding="ascii").encode("ascii")) for s in SOURCES}
    frozen = json.loads((ROOT.parent/"core/results.json").read_text(encoding="ascii"))
    for name in SOURCES[:2]+(SOURCES[3],):
        require(hashes[name] == frozen["source_sha256_lf"][Path(name).name], "core source changed")
    good = [j for j in jobs if j["fault"] < 5 and not j["status"]]
    for bf in (True, False):
        require({j["beats"] for j in good if j["bf16"] == bf} == set(range(1,32)), "length coverage")
    nreset = sum(j["fault"]>=5 for j in jobs)
    totals = dict(jobs=len(jobs), completed=len(jobs)-nreset, reset=nreset,
                  reads=sum(j["reads"] for j in jobs), stores=sum(j["writes"] for j in jobs))
    lines = Counter(str(j["status"]) for j in jobs if j["fault"] < 5)
    status = {str(n): lines[str(n)] for n in range(4)}
    text = "PASS " + " ".join(f"{k}={v}" for k,v in totals.items())
    # Freeze the observed service and backpressure counts for this test RAM.
    text += " cycles=24223 req_stall=2776 done_stall=578"
    return data, {"coverage": totals, "completed_by_status": status, "simulator_pass_line": text,
                  "sources_sha256_lf": hashes, "cases_sha256_lf": digest(data),
                  "jobs_sha256": digest(json.dumps(jobs,sort_keys=True).encode("ascii"))}


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding="utf-8", errors="replace", timeout=240)


def simulate(cwd, sources, line, failure=None):
    built = run(["iverilog", "-g2012", "-s", "tb_tile", "-o", "sim", *sources, ROOT/"tb_tile.sv"], cwd)
    require(built.returncode == 0, "compile failed\n"+built.stdout[-1800:])
    result = run(["vvp", "sim", "+CASES=cases.txt"], cwd)
    if not failure:
        require(result.returncode == 0 and line in result.stdout.splitlines(),
                "simulation failed\n"+result.stdout[-1800:])
        return
    hit = re.search(r"FATAL: .*?: (.*?) job=(\d+)", result.stdout)
    require(result.returncode != 0 and hit and hit[1] == failure,
            "mutant escaped or failed for another reason: "+failure+"\n"+result.stdout[-1800:])
    return {"failure": hit[1], "job": int(hit[2])}


def live(data, ref, gate):
    with tempfile.TemporaryDirectory(prefix="m12tile-") as directory:
        folder = Path(directory)
        (folder/"cases.txt").write_bytes(data)
        line = ref["simulator_pass_line"]
        if gate:
            netlist, cells = (p.resolve(strict=True) for p in gate)
            simulate(folder, [cells, netlist], line)
            print("GATE", line)
            return
        rtl = [ROOT / s for s in RTL]
        simulate(folder, rtl, line)
        print("RTL", line)
        controls = {}
        body = rtl[-1].read_text(encoding="ascii")
        for name, (before, after, failure) in MUTATIONS.items():
            require(body.count(before) == 1, "non-unique mutation "+name)
            copy = folder/"mutated.v"
            copy.write_text(body.replace(before, after), encoding="ascii")
            controls[name] = simulate(folder, [*rtl[:-1], copy], line, failure)
        version = run(["iverilog", "-V"], folder).stdout.splitlines()[0]
        return {**ref, "negative_controls": controls, "iverilog": version}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--rtl", action="store_true", help="rerun RTL and all negative controls")
    mode.add_argument("--gate", type=Path, nargs=2, metavar=("NETLIST", "CELLS"),
                      help="simulate with a zero-delay netlist and cell models")
    parser.add_argument("--vectors", type=Path, help="export input cases")
    parser.add_argument("--record", action="store_true", help="refresh evidence after --rtl")
    args = parser.parse_args()
    if args.record and not args.rtl:
        parser.error("--record requires --rtl")
    data, ref = reference()
    report = ROOT / "results.json"
    if args.record:
        result = live(data, ref, None)
        report.write_bytes((json.dumps(result, indent=2, sort_keys=True)+"\n").encode("ascii"))
    saved = json.loads(report.read_text(encoding="ascii"))
    require(all(saved.get(k) == v for k, v in ref.items()), "saved evidence differs from oracle or source")
    require(saved["iverilog"].startswith("Icarus Verilog version "), "missing tool identity")
    controls = saved["negative_controls"]
    require(controls.keys() == MUTATIONS.keys(), "control list changed")
    for name, item in controls.items():
        require(item["failure"] == MUTATIONS[name][2] and item["job"] == FIRST_JOB[name],
                "invalid saved control "+name)
    if args.vectors:
        args.vectors.write_bytes(data)
    if args.rtl and not args.record:
        replay = live(data, ref, None)
        require(replay["negative_controls"] == controls, "negative-control failure changed")
    if args.gate:
        live(data, ref, args.gate)
    print("PASS M12 R3 tile archive,", ref["coverage"]["jobs"], "jobs,",
          len(controls), "negative controls")


if __name__ == "__main__":
    main()
