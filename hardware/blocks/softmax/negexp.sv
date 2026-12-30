`timescale 1ns/1ps
`default_nettype none

// Approximate exp(-delta * 2^-frac_bits) as Q1.30. Four registered stages.
module negexp (
    input wire clk, advance,
    input wire [15:0] delta,
    input wire [3:0] frac_bits,
    input wire keep,
    output reg [30:0] weight
);
    // Knots of 2^(-x) on [0,1] spaced by 1/32. Each entry holds the
    // left endpoint and the positive drop to the next endpoint.
    function automatic [55:0] segment(input [4:0] addr);
        begin
            case (addr)
`include "segments.svh"
            endcase
        end
    endfunction

    reg [32:0] product1;
    reg [3:0] frac1;
    reg keep1;
    always @(posedge clk) if (advance) begin
        product1 <= delta * 17'd94548; // nearest integer to log2(e) * 65536
        frac1 <= frac_bits;
        keep1 <= keep;
    end
    wire [32:0] z = product1 >> frac1;
    reg [30:0] left2;
    reg [24:0] drop2;
    reg [10:0] part2;
    reg [4:0] shift2;
    reg keep2;
    always @(posedge clk) if (advance) begin
        {left2,drop2} <= segment(z[15:11]);
        part2 <= z[10:0];
        shift2 <= z[20:16];
        keep2 <= keep1 && z[32:16] < 31;
    end
    wire [35:0] correction = drop2 * part2;
    reg [30:0] interp3;
    reg [4:0] shift3;
    always @(posedge clk) if (advance) begin
        interp3 <= keep2 ? left2 - correction[35:11] - correction[10] : 31'b0;
        shift3 <= shift2;
    end
    wire [31:0] scaled = {interp3,1'b0} >> shift3;
    always @(posedge clk) if (advance)
        weight <= scaled[31:1] + scaled[0];
endmodule

`default_nettype wire
