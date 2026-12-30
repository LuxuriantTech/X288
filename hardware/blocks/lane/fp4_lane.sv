`timescale 1ns/1ps
`default_nettype none
// One X288 lane, from two groups of sixteen FP4 codes to a scaled FP32 term.
// The two local gains advance exactly when the short dot-product advances.
module fp4_lane(
    input wire clk, rst, in_valid,
    output wire in_ready,
    input wire [63:0] a, b,
    input wire [7:0] scale_a, scale_b,
    output wire out_valid,
    input wire out_ready,
    output wire invalid,
    output wire [31:0] fp32_bits
);
    wire dot_valid, scale_ready;
    wire signed [15:0] dot;
    reg [15:0] stage1, stage2;
    always @(posedge clk) if (in_ready) begin
        stage1 <= {scale_a,scale_b};
        stage2 <= stage1;
    end
    fp4_dot16_short dots(.clk(clk), .rst(rst), .in_valid(in_valid), .in_ready(in_ready),
                        .a(a), .b(b), .out_valid(dot_valid), .out_ready(scale_ready), .dot_q4(dot));
    fp4_scale scale(.clk(clk), .rst(rst), .in_valid(dot_valid), .in_ready(scale_ready),
                    .dot_q4(dot), .scale_a(stage2[15:8]), .scale_b(stage2[7:0]),
                    .out_valid(out_valid), .out_ready(out_ready),
                    .invalid(invalid), .fp32_bits(fp32_bits));
endmodule
`default_nettype wire
