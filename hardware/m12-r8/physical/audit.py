"""Offline consistency checks for the R8 bank. No PDK, tools or third-party packages."""
import hashlib
import json
from pathlib import Path
import re
import rails
from rails import require
import signals
from replay import CORNERS, HERE, MEMORY, REF, reference, vectors


def text(name):
    return reference(name).decode("utf-8")


def number(pattern, source):
    matches = re.findall(pattern, source)
    require(matches, pattern)
    return int(matches[-1])


def timing(corner):
    log = text(corner + ".log")
    rpt = text("routed-" + corner + ".rpt")
    sram = text("sram-routed-" + corner + ".rpt")
    for line in ("Found 0 unannotated drivers.", "Found 0 partially unannotated drivers.",
                 "SRAM_OUTS 32", "ELECTRICAL_BYTES 0", "COMPLETE " + corner):
        require(line in log.splitlines(), line)
    require("unconstrained" not in log and "missing" not in log, "check_setup")
    slack = {}
    for kind in ("max", "min"):
        m = re.search(r"worst slack " + kind + r" (-?\d+\.\d+)", log)
        require(m and float(m[1]) > 0 and f"FAILURES {kind} 0" in log and
                f"tns {kind} 0.00000" in log, "timing failure")
        slack[kind] = m[1]
    require(re.findall(r"(\S+)\s+slack \(MET\)", rpt) == [slack["min"], slack["max"]], "slack")
    require("u_sram/A_DOUT[26]" in rpt and "Endpoint: rsp_data[26]" in rpt and
            "clock network delay (propagated)" in rpt, "critical path")
    require(sram.count("Startpoint: u_sram") == 2 and sram.count("slack (MET)") == 2, "SRAM checks")
    return dict(setup_ns=float(slack["max"]), hold_ns=float(slack["min"]))


def report():
    verilog, design = text("routed.v"), text("routed.def")
    macro = signals.endpoints(verilog, design)
    logic = signals.logic(verilog, design)
    require("DIEAREA ( 0 0 ) ( 540000 355000 ) ;" in design and
            "COMPONENTS 502 ;" in design and "PINS 171 ;" in design and
            "SPECIALNETS 2 ;" in design and "NETS 664 ;" in design, "floorplan")
    require(len(re.findall(r"^  sg13g2_", text("mapped.v"), re.M)) == 356 and
            "Chip area for module '\\m12_bank': 3129.764400" in text("synth.log"), "mapping")
    route = text("route.log")
    for stage in ("floor", "place", "route"):
        for rail in ("VDD", "VSS"):
            require(f"All shapes on net {rail} are connected." in text(stage + ".log"), stage + rail)
    require("Total number of Sinks: 7." in text("place.log"), "clock sinks")
    require(number(r"Number of violations = (\d+)", route) == 0 and "ROUTED 1" in route and
            "ROUTER_MARKER_BYTES 0" in route and "DRT-0418" not in route, "routing")
    require("DRT-0349" in route, "missing router scope warning")
    reload_log = text("reload.log")
    for kind in ("pin", "net"):
        require(f"Found 0 {kind} violations." in reload_log, "antenna " + kind)
    require("Design area 84983 um^2" in reload_log, "area")
    contacts = rails.check(design, json.loads(text("landing.json")))
    require(contacts == json.loads(text("connections.json")), "supply contacts")
    probe = json.loads(text("probe.json"))
    layout = json.loads(text("m12_bank.json"))
    require(probe["sha256"] == hashlib.sha256(reference("m12_bank.gds")).hexdigest(), "GDS digest")
    require(layout["standard_cells"] == logic["cells"] and layout["power_arrays"] == contacts["via_arrays"]
            and layout["top"] == probe["top"] == "m12_bank", "GDS placement")
    require(probe["distinct_supply_components"] == 2 and probe["pins"] ==
            {pin: row["strips"] for pin, row in contacts["macros"][0]["rails"].items()}, "rail probes")
    sdc = text("final.sdc")
    for token, count in (("create_clock -name core_clk -period 10.0000", 1), ("set_propagated_clock", 1),
                         ("set_clock_uncertainty -setup 0.2500", 1), ("set_clock_uncertainty -hold 0.0800", 1),
                         ("set_input_delay 0.4000", 130), ("set_input_delay 1.5000", 130),
                         ("set_input_transition", 130), ("set_load", 38),
                         ("set_output_delay -0.1500", 38), ("set_output_delay 1.5000", 38)):
        require(sdc.count(token) == count, token)
    require(not re.search("false_path|multicycle", sdc), "unexpected timing exception")
    require(text("routed.spef").count("\n*D_NET ") == logic["nets"] and
            "Extract 664 nets" in text("typ.log"), "extracted net count")
    _, gate = vectors()
    require(gate == json.loads((MEMORY / "verified.json").read_bytes())["modes"]["1"], "stimulus")
    require(text("gate.log").splitlines()[0] == gate["simulator_result"], "gate replay")
    paths = [*REF.glob("*"), *HERE.glob("*.tcl"), *HERE.glob("*.ys"), HERE / "sources.json",
             MEMORY / "m12_bank.v", MEMORY / "tb_bank.sv"]
    hashes = {p.relative_to(HERE.parent).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    return dict(design="m12_bank", fair=1, clock_ns=10, die_um=[540, 355], design_area_um2=84983,
                mapped_logic_um2=3129.7644, macro=macro, logic=logic,
                route=dict(drt_length_um=number(r"Total wire length = (\d+)", route),
                           vias=number(r"Total number of vias = (\d+)", route),
                           drt_markers=[int(i) for i in re.findall(r"Number of violations = (\d+)", route)]),
                power=dict(strips=contacts["strips"], via_arrays=contacts["via_arrays"],
                           via_cuts=contacts["via_cuts"]), gate=gate,
                timing={corner: timing(corner) for corner in CORNERS}, sha256=hashes)


def negative_controls():
    design, verilog = text("routed.def"), text("routed.v")
    landing = json.loads(text("landing.json"))
    for label, fn, args in (
        ("wrong SRAM tie", signals.endpoints, (verilog.replace(".A_BIST_EN(net113)", ".A_BIST_EN(net6)"), design)),
        ("signal disagreement", signals.endpoints, (verilog, design.replace("u_sram A_DOUT[29]", "u_sram A_WRONG"))),
        ("logic or top terminal", signals.logic, (verilog.replace(".A(reset)", ".A(clk)", 1), design)),
        ("power pin associations", rails.check, (design.replace("( * VDDARRAY! )", ""), landing)),
        ("missing grid layer", rails.check, (design.replace("via4_5_2810_", "missing_"), landing)),
    ):
        try:
            fn(*args)
        except ValueError as exc:
            require(label in str(exc), f"unexpected failure for {label}: {exc}")
        else:
            raise ValueError(f"fault escaped: {label}")


def main():
    require(report() == json.loads((HERE / "summary.json").read_bytes()), "physical evidence differs")
    negative_controls()
    print("PASS R8 physical archive, connections, timing records and five corruption tests (no EDA rerun)")


if __name__ == "__main__":
    main()
