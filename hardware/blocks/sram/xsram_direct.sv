`timescale 1ns/1ps
`default_nettype none
// Projection-only SRAM. One 64-bit bank per packet field, no lane permutation.
// The common 11-bit row selects one of two slots, 64 groups and 16 steps.
// Nonblocking assigns model old data on read/write to the same address.
module xsram_direct(
    input wire clk, we_a, we_b, wslot,
    input wire [5:0] wgroup,
    input wire [3:0] wstep,
    input wire [1151:0] wwords,
    input wire re, slot,
    input wire [5:0] k_group,
    input wire [3:0] step,
    output wire [1151:0] words
);
    wire [10:0] rd = {slot,k_group,step};
    wire [10:0] wr = {wslot,wgroup,wstep};
    genvar b;
    generate for (b=0;b<18;b=b+1) begin: banks
        reg [63:0] mem [0:2047];
        reg [63:0] q;
        wire wr_en = b<9 ? we_a : we_b;
        always @(posedge clk) begin
            if (re) q <= mem[rd];
            if (wr_en) mem[wr] <= wwords[b*64 +: 64];
        end
        assign words[b*64 +: 64] = q;
    end endgenerate
endmodule
`default_nettype wire
