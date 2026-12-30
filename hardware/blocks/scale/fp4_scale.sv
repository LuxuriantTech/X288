`timescale 1ns/1ps
`default_nettype none

// One scaled block contribution. No accumulation and no tensor-wide gain.
// An invalid transaction retires in order with invalid=1 and fp32_bits=0.
module fp4_scale (
    input  wire               clk,
    input  wire               rst,
    input  wire               in_valid,
    output wire               in_ready,
    input  wire signed [15:0] dot_q4,
    input  wire [7:0]         scale_a,
    input  wire [7:0]         scale_b,
    output wire               out_valid,
    input  wire               out_ready,
    output reg                invalid,
    output reg [31:0]         fp32_bits
);
    reg [2:0] valid;
    wire advance = !valid[2] || out_ready;
    assign in_ready = !rst && advance;
    assign out_valid = valid[2];
    always @(posedge clk) begin
        if (rst) valid <= 0;
        else if (advance) valid <= {valid[1:0], in_valid};
    end

    // Stage 1. Scale = m * 2^(e-10), where e=max(1, raw exponent).
    // The biased exponent assumes bit 18 of the product is the leading 1:
    // 127 + 18 - 2 (quarter units) - 10 - 10 = 123.
    wire [3:0] raw_a = scale_a[6:3];
    wire [3:0] raw_b = scale_b[6:3];
    wire [3:0] ma = {|raw_a, scale_a[2:0]};
    wire [3:0] mb = {|raw_b, scale_b[2:0]};
    wire [3:0] ea = (raw_a == 0) ? 4'd1 : raw_a;
    wire [3:0] eb = (raw_b == 0) ? 4'd1 : raw_b;
    wire bad = scale_a > 8'd126 || scale_b > 8'd126 ||
               dot_q4 < -16'sd2304 || dot_q4 > 16'sd2304;
    wire [15:0] magnitude = dot_q4[15] ? -dot_q4 : dot_q4;
    reg [11:0] q1;
    reg [7:0] mm1, exp1;
    reg sign1, bad1;
    always @(posedge clk) if (advance) begin
        q1 <= magnitude[11:0];
        mm1 <= ma * mb;
        exp1 <= 8'd123 + ea + eb;
        sign1 <= dot_q4[15];
        bad1 <= bad;
    end

    // Stage 2. At most 2304 * 15 * 15 = 518400, exactly 19 bits.
    reg [18:0] product2;
    reg [7:0] exp2;
    reg sign2, bad2;
    always @(posedge clk) if (advance) begin
        product2 <= q1 * mm1;
        exp2 <= exp1;
        sign2 <= sign1;
        bad2 <= bad1;
    end

    // Stage 3. Count leading zeros and align in the same five binary steps.
    // The implicit bit reaches bit 31. No nonzero fraction bits are dropped.
    wire [31:0] x = {product2, 13'b0};
    wire n16 = !(|x[31:16]);
    wire [31:0] x16 = n16 ? (x << 16) : x;
    wire n8 = !(|x16[31:24]);
    wire [31:0] x8 = n8 ? (x16 << 8) : x16;
    wire n4 = !(|x8[31:28]);
    wire [31:0] x4 = n4 ? (x8 << 4) : x8;
    wire n2 = !(|x4[31:30]);
    wire [31:0] x2 = n2 ? (x4 << 2) : x4;
    wire n1 = !x2[31];
    wire [31:0] x1 = n1 ? (x2 << 1) : x2;
    wire [7:0] biased = exp2 - {3'b0,n16,n8,n4,n2,n1};
    always @(posedge clk) if (advance) begin
        invalid <= bad2;
        fp32_bits <= (bad2 || product2 == 0) ? 32'b0 : {sign2, biased, x1[30:8]};
    end
endmodule

`default_nettype wire
