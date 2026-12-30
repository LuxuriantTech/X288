`timescale 1ns/1ps
`default_nettype none
// 128 W12 values occupy one 64-byte high-plane beat and two low-plane beats.
// Each input must carry kind 0,1,2 in that order. The physical planes need not be adjacent.
// One output holds 64 expanded half-precision bit patterns.
module x288_w12 (
    input wire clk, rst,
    input wire [1:0] kind,
    input wire [511:0] beat,
    input wire in_valid,
    output wire in_ready,
    output wire out_valid,
    input wire out_ready,
    output wire out_last,
    output wire [1023:0] expanded,
    output reg fault
);
    reg [1:0] phase;
    reg [511:0] high;
    reg [511:0] low;
    reg last, pending;
    assign in_ready = !rst && !fault && (!pending || out_ready);
    assign out_valid = !rst && !fault && pending;
    assign out_last = last;
    wire [255:0] selected = last ? high[511:256] : high[255:0];
    for (genvar i=0; i<64; i=i+1) begin: lanes
        wire [3:0] header = selected[i*4 +: 4];
        assign expanded[i*16 +: 16] = {header[3], 1'b0, header[2:0], low[i*8 +: 8], 3'b000};
    end
    always @(posedge clk) begin
        if (rst) begin
            phase <= 0;
            pending <= 0;
            fault <= 0;
            last <= 0;
        end else if (!fault) begin
            if (out_valid && out_ready)
                pending <= 0;
            if (in_valid && in_ready) begin
                if (kind != phase) begin
                    fault <= 1;
                    pending <= 0;
                end else if (phase==0) begin
                    high <= beat;
                    phase <= 1;
                end else begin
                    low <= beat;
                    last <= phase==2;
                    pending <= 1;
                    phase <= phase==2 ? 0 : 2;
                end
            end
        end
    end
endmodule
`default_nettype wire
