"""Expose the exact synchronous SRAM boundary for a standard-cell trial."""
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
P=ROOT/"rtl"


def replace(a,x,y):
    if a.count(x)!=1:
        raise ValueError("Unexpected RTL, inspect SRAM cut before proceeding: "+x)
    return a.replace(x,y)


PORTS="""    output [3:0] bank_we, bank_re,
    output [39:0] bank_row,
    output [131:0] bank_wdata,
    input [131:0] bank_rdata,
"""


def export(d):
    d.mkdir(exist_ok=True,parents=True)
    for name in ("m12_quad.v","m12_core.v","m12_bf16_mac.v"):
        shutil.copyfile(P/name,d/name)
    s=(P/"m12_sram.v").read_text(encoding="utf-8")
    s=replace(s,"    input clk, reset,",PORTS+"    input clk, reset,")
    s=replace(s,"        reg [32:0] mem [0:1023];\n        reg [32:0] q;","        wire [32:0] q = bank_rdata[b*33+:33];")
    s=replace(s,"""        always @(posedge clk) begin
            if (store) mem[row] <= {^data, data};
            if (load) q <= mem[row];
            is_read <= load;
        end""","""        assign bank_we[b] = store;
        assign bank_re[b] = load;
        assign bank_row[b*10+:10] = row;
        assign bank_wdata[b*33+:33] = {^data, data};
        always @(posedge clk) is_read <= load;""")
    (d/"m12_sram.v").write_text(s,encoding="utf-8",newline="\n")
    c=(P/"m12_cluster.v").read_text(encoding="utf-8")
    c=replace(c,"    input clk, reset,",PORTS+"    input clk, reset,")
    c=replace(c," storage(\n",""" storage(
        .bank_we(bank_we), .bank_re(bank_re), .bank_row(bank_row),
        .bank_wdata(bank_wdata), .bank_rdata(bank_rdata),
""")
    (d/"m12_cluster.v").write_text(c,encoding="utf-8",newline="\n")


def dispatch(d):
    export(d)
    f=(ROOT/"dispatch/m12_dispatch.v").read_text(encoding="utf-8")
    f=replace(f,"    input clk, reset,",PORTS+"    input clk, reset,")
    f=replace(f," cluster(\n" if " cluster(\n" in f else " cluster (\n",""" cluster (
        .bank_we(bank_we), .bank_re(bank_re), .bank_wdata(bank_wdata),
        .bank_row(bank_row), .bank_rdata(bank_rdata),
""")
    (d/"m12_dispatch.v").write_text(f,encoding="utf-8",newline="\n")


if __name__=="__main__":
    (dispatch if "--dispatch" in sys.argv else export)(Path(sys.argv[1]))
