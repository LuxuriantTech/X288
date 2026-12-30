`timescale 1ns/1ps
`default_nettype none

// Two signed dot128 partials for one common scale. Valid inputs arise
// from q in [-119,119], hi=floor((q+8)/16), lo=q-16*hi.
module dot128_recombine (
    input  wire signed [31:0] dot_lo,
    input  wire signed [31:0] dot_hi,
    output wire signed [31:0] dot
);
    assign dot = dot_lo + (dot_hi <<< 4);
endmodule

// Both planes are transferred together. Each uses low nibble first.
module dot128_dual #(
    parameter integer LANES = 4
) (
    input  wire                    clk,
    input  wire                    rst,
    input  wire                    in_valid,
    output wire                    in_ready,
    input  wire [4*LANES-1:0]      w_lo,
    input  wire [4*LANES-1:0]      w_hi,
    input  wire [8*LANES-1:0]      a,
    output wire                    out_valid,
    input  wire                    out_ready,
    output wire signed [31:0]      dot
);
    wire ready_lo, ready_hi, valid_lo, valid_hi;
    wire signed [31:0] dot_lo, dot_hi;
    assign in_ready = ready_lo && ready_hi;
    assign out_valid = valid_lo && valid_hi;
    wire accept = in_valid && in_ready;
    wire retire = out_ready && out_valid;

    dot128 #(.LANES(LANES)) low_plane (
        .clk(clk), .rst(rst), .in_valid(accept), .in_ready(ready_lo),
        .w(w_lo), .a(a), .out_valid(valid_lo), .out_ready(retire), .dot(dot_lo)
    );
    dot128 #(.LANES(LANES)) high_plane (
        .clk(clk), .rst(rst), .in_valid(accept), .in_ready(ready_hi),
        .w(w_hi), .a(a), .out_valid(valid_hi), .out_ready(retire), .dot(dot_hi)
    );
    dot128_recombine combine (.dot_lo(dot_lo), .dot_hi(dot_hi), .dot(dot));
endmodule

`default_nettype wire
