`timescale 1ns/1ps
`default_nettype none

// One of four output components. The caller supplies sixteen unsigned Q1.30
// weights and sixteen signed INT8 values (unit 1/16) for every valid beat.
module value_lane (
    input wire clk, clear, take, accumulate,
    input wire [495:0] weights,
    input wire [127:0] values,
    input wire launch, divide, finish, suppress,
    input wire [54:0] denominator,
    input wire [69:0] trial_den,
    output reg [15:0] result
);
    reg signed [39:0] product [0:15];
    reg signed [41:0] partial [0:3];
    reg signed [43:0] block_sum;
    reg signed [62:0] accumulator;
    genvar i;
    generate
        for (i=0;i<16;i=i+1) begin : terms
            wire signed [31:0] w = {1'b0,weights[31*i +: 31]};
            wire signed [7:0] v = values[8*i +: 8];
            always @(posedge clk) if (take) product[i] <= w * v;
        end
        for (i=0;i<4;i=i+1) begin : subtotal
            always @(posedge clk)
                partial[i] <= (product[4*i] + product[4*i+1]) +
                              (product[4*i+2] + product[4*i+3]);
        end
    endgenerate
    always @(posedge clk)
        block_sum <= (partial[0]+partial[1]) + (partial[2]+partial[3]);
    wire signed [62:0] next_sum = accumulator + {{19{block_sum[43]}},block_sum};
    always @(posedge clk) begin
        if (clear) accumulator <= 0;
        else if (accumulate) accumulator <= next_sum;
    end

    // At most 2^24 terms, each bounded by 128 * 2^30. The absolute
    // numerator is <= 2^61, so eight more fractional bits fit in 70 bits.
    wire [62:0] magnitude = next_sum[62] ? -next_sum : next_sum;
    reg [69:0] rem;
    reg [15:0] quotient;
    reg negative;
    wire ge = rem >= trial_den;
    wire [69:0] residue = ge ? rem - trial_den : rem;
    wire [15:0] next_q = {quotient[14:0],ge};
    wire [70:0] twice = {residue,1'b0};
    wire [70:0] den = {16'b0,denominator};
    wire up = twice > den || (twice == den && next_q[0]);
    wire [15:0] rounded = next_q + up;
    always @(posedge clk) begin
        if (launch) begin
            rem <= {magnitude[61:0],8'b0};
            quotient <= 0;
            negative <= next_sum[62];
        end else if (divide) begin
            rem <= residue;
            quotient <= next_q;
            if (finish)
                result <= suppress ? 16'b0 : negative ? -rounded : rounded;
        end
    end
endmodule

`default_nettype wire
