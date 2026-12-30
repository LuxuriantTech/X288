`timescale 1ns/1ps
`default_nettype none

// Binary32 add, RNE. Every rising edge accepts one pair. The pair sampled
// at n appears after n+3 and may be captured at n+4. No bubbles or reset.
module xadd_pipe (
    input wire clk,
    input wire [31:0] a,
    input wire [31:0] b,
    output wire [31:0] y
);
    // 1. Sort, classify and calculate both alignment distances in parallel.
    wire a_large = a[30:0] >= b[30:0];
    wire [7:0] ea = (a[30:23] == 0) ? 8'd1 : a[30:23];
    wire [7:0] eb = (b[30:23] == 0) ? 8'd1 : b[30:23];
    wire [23:0] ma = {|a[30:23], a[22:0]};
    wire [23:0] mb = {|b[30:23], b[22:0]};
    wire [7:0] gap_ab = ea - eb;
    wire [7:0] gap_ba = eb - ea;
    wire opposite = a[31] ^ b[31];
    wire nan = (a[30:0] > 31'h7f800000) || (b[30:0] > 31'h7f800000) ||
               (opposite && ea == 255 && eb == 255);
    reg [23:0] hi1, lo1;
    reg [7:0] exp1;
    reg [4:0] shift1;
    reg sign1, sub1, nan1, inf1;
    always @(posedge clk) begin
        hi1 <= a_large ? ma : mb;
        lo1 <= a_large ? mb : ma;
        exp1 <= a_large ? ea : eb;
        shift1 <= a_large ? (gap_ab >= 27 ? 5'd27 : gap_ab[4:0])
                          : (gap_ba >= 27 ? 5'd27 : gap_ba[4:0]);
        sign1 <= (a[30:0] == b[30:0]) ? (a[31] & b[31]) : (a_large ? a[31] : b[31]);
        sub1 <= opposite;
        nan1 <= nan;
        inf1 <= ea == 255 || eb == 255;
    end

    // 2. Align with guard, round and sticky; add or take magnitude difference.
    // The marker bounds cancellation normalization at effective exponent 1.
    wire [53:0] split = {lo1, 30'b0} >> shift1;
    wire [27:0] small_aligned = {1'b0, split[53:28], |split[27:0]};
    wire [27:0] large_aligned = {1'b0,hi1,3'b0};
    wire [4:0] max_left = exp1 >= 28 ? 5'd27 : exp1[4:0] - 5'd1;
    reg [27:0] total2;
    reg [7:0] exp2;
    reg [4:0] max_left2;
    reg sign2, nan2, inf2;
    always @(posedge clk) begin
        total2 <= large_aligned + (small_aligned ^ {28{sub1}}) + sub1;
        max_left2 <= max_left;
        exp2 <= exp1;
        sign2 <= sign1;
        nan2 <= nan1;
        inf2 <= inf1;
    end

    // 3. Count leading zeros in a binary tree. The marker is present only
    // in the detector, never in the value shifted into the significand.
    wire [31:0] probe = {total2[26:0], 5'b0} | (32'h80000000 >> max_left2);
    wire z16 = !(|probe[31:16]);
    wire [15:0] h16 = z16 ? probe[15:0] : probe[31:16];
    wire z8 = !(|h16[15:8]);
    wire [7:0] h8 = z8 ? h16[7:0] : h16[15:8];
    wire z4 = !(|h8[7:4]);
    wire [3:0] h4 = z4 ? h8[3:0] : h8[7:4];
    wire z2 = !(|h4[3:2]);
    wire z1 = z2 ? !h4[1] : !h4[3];
    wire [4:0] left = {z16,z8,z4,z2,z1};
    reg [26:0] norm3;
    reg [7:0] exp3;
    reg sign3, nan3, inf3;
    always @(posedge clk) begin
        norm3 <= total2[27] ? {total2[27:2], |total2[1:0]} : (total2[26:0] << left);
        exp3 <= total2[27] ? exp2 + 8'd1 : exp2 - {3'b0,left};
        sign3 <= sign2;
        nan3 <= nan2;
        inf3 <= inf2;
    end

    // 4. Round once, allowing carry into the exponent, and encode specials.
    wire inc = norm3[2] && (norm3[3] || norm3[1] || norm3[0]);
    wire [24:0] rounded = {1'b0,norm3[26:3]} + inc;
    wire [7:0] exponent = rounded[24] ? exp3 + 8'd1 : (rounded[23] ? exp3 : 8'd0);
    reg [31:0] result4;
    always @(posedge clk) begin
        if (nan3) result4 <= 32'h7fc00000;
        else if (inf3 || exponent == 255) result4 <= {sign3, 8'hff, 23'b0};
        else result4 <= {sign3, exponent, rounded[22:0]};
    end
    assign y = result4;
endmodule

`default_nettype wire
