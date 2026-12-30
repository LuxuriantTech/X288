`timescale 1ns/1ps
`default_nettype none

// Two-stage implementation. Each group of four products is reduced
// combinationally before registering its 11-bit signed partial sum.
module fp4_dot16_short (
    input  wire               clk,
    input  wire               rst,
    input  wire               in_valid,
    output wire               in_ready,
    input  wire [63:0]        a,
    input  wire [63:0]        b,
    output wire               out_valid,
    input  wire               out_ready,
    output wire signed [15:0] dot_q4
);
    reg [1:0] valid;
    wire advance = !valid[1] || out_ready;
    assign in_ready = !rst && advance;
    assign out_valid = valid[1];
    always @(posedge clk) begin
        if (rst) valid <= 0;
        else if (advance) valid <= {valid[0], in_valid};
    end

    // Twice the unsigned magnitude is m << e. The 2-bit significand
    // m has an implicit leading one only for nonzero exponent fields.
    function automatic signed [8:0] mul_q4(input [3:0] x, input [3:0] y);
        reg [1:0] mx, my, ex, ey;
        reg [3:0] m;
        reg [2:0] e;
        reg [7:0] p;
        begin
            mx = {|x[2:1], x[0]};
            my = {|y[2:1], y[0]};
            ex = x[2] ? (x[1] ? 2'd2 : 2'd1) : 2'd0;
            ey = y[2] ? (y[1] ? 2'd2 : 2'd1) : 2'd0;
            m = mx * my;
            e = ex + ey;
            p = {4'b0, m} << e;
            mul_q4 = (x[3] ^ y[3]) ? -$signed({1'b0, p}) : $signed({1'b0, p});
        end
    endfunction

    wire signed [10:0] partial [0:3];
    genvar i;
    generate
        for (i = 0; i < 4; i = i+1) begin : group
            wire signed [8:0] p0 = mul_q4(a[16*i    +: 4], b[16*i    +: 4]);
            wire signed [8:0] p1 = mul_q4(a[16*i+4  +: 4], b[16*i+4  +: 4]);
            wire signed [8:0] p2 = mul_q4(a[16*i+8  +: 4], b[16*i+8  +: 4]);
            wire signed [8:0] p3 = mul_q4(a[16*i+12 +: 4], b[16*i+12 +: 4]);
            reg signed [10:0] sum4;
            always @(posedge clk)
                if (advance) sum4 <= (p0 + p1) + (p2 + p3);
            assign partial[i] = sum4;
        end
    endgenerate
    reg signed [12:0] sum16;
    always @(posedge clk)
        if (advance) sum16 <= (partial[0] + partial[1]) + (partial[2] + partial[3]);
    assign dot_q4 = {{3{sum16[12]}}, sum16};
endmodule

`default_nettype wire
