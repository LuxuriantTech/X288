`timescale 1ns/1ps
`default_nettype none
// Study wrapper only. In both versions a transfer occurs each ready cycle.
// Invalid factors on an active pair must survive, even opposite a zero.
module measured_lane #(
    parameter ISOLATE = 0
)(
    input wire clk, rst, in_valid, out_ready, row_on, col_on,
    input wire [63:0] a, w,
    input wire [7:0] sa, sw,
    output wire in_ready, out_valid, invalid,
    output wire [31:0] fp32_bits
);
    wire zero_ok = (sa == 0 && sw <= 126) || (sw == 0 && sa <= 126);
    // 0 = base, 1 = row/column and zero, 2 = row/column only.
    wire clamp = (ISOLATE != 0) && (!row_on || !col_on || (ISOLATE == 1 && zero_ok));
    fp4_lane lane(
        .clk(clk), .rst(rst), .in_valid(in_valid), .in_ready(in_ready),
        .a(clamp ? 64'b0 : a), .b(clamp ? 64'b0 : w),
        .scale_a(clamp ? 8'b0 : sa), .scale_b(clamp ? 8'b0 : sw),
        .out_valid(out_valid), .out_ready(out_ready),
        .invalid(invalid), .fp32_bits(fp32_bits)
    );
endmodule
`default_nettype wire

