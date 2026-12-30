`timescale 1ns/1ps
`default_nettype none

// LANES divides 128. Each block contains exactly 128 / LANES transfers.
// The first weight of each transfer occupies w[3:0], its activation a[7:0].
module dot128 #(
    parameter integer LANES = 4
) (
    input  wire                    clk,
    input  wire                    rst,
    input  wire                    in_valid,
    output wire                    in_ready,
    input  wire [4*LANES-1:0]      w,
    input  wire [8*LANES-1:0]      a,
    output reg                     out_valid,
    input  wire                    out_ready,
    output reg signed [31:0]       dot
);
    localparam integer BEATS = 128 / LANES;
    localparam integer COUNT_BITS = (BEATS > 1) ? $clog2(BEATS) : 1;
    localparam [COUNT_BITS-1:0] LAST = COUNT_BITS'(BEATS-1);

    reg [COUNT_BITS-1:0] count;
    reg signed [31:0] acc;

    // Binary reduction, with leaves starting at index LANES and root at 1.
    wire signed [31:0] tree [1:2*LANES-1];
    genvar i;
    generate
        if (LANES < 1 || LANES > 128 || (128 % LANES) != 0) begin : bad_lanes
            initial $fatal(1, "LANES must be a positive divisor of 128");
        end
        for (i = 0; i < LANES; i = i+1) begin : leaf
            wire signed [3:0] weight = w[4*i +: 4];
            wire signed [7:0] activation = a[8*i +: 8];
            wire signed [11:0] product = weight * activation;
            assign tree[LANES+i] = {{20{product[11]}}, product};
        end
        for (i = 1; i < LANES; i = i+1) begin : node
            assign tree[i] = tree[2*i] + tree[2*i+1];
        end
    endgenerate
    wire signed [31:0] next_sum = acc + tree[1];

    // A blocked result freezes the entire input. On its retirement the
    // first transfer of the following block can enter on the same edge.
    assign in_ready = !rst && (!out_valid || out_ready);
    always @(posedge clk) begin
        if (rst) begin
            count     <= 0;
            acc       <= 0;
            dot       <= 0;
            out_valid <= 0;
        end else if (in_ready) begin
            out_valid <= 0;
            if (in_valid) begin
                if (count == LAST) begin
                    dot       <= next_sum;
                    out_valid <= 1;
                    acc       <= 0;
                    count     <= 0;
                end else begin
                    acc   <= next_sum;
                    count <= count + 1'b1;
                end
            end
        end
    end
endmodule

`default_nettype wire
