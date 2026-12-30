`timescale 1ns/1ps
`default_nettype none

// 64-bit word addresses. There is one logical write, up to 18 reads per edge.
// Read-before-write for a same-word collision. No implicit memory initialization.
module xsram(
    input wire clk, we,
    input wire [15:0] waddr,
    input wire [63:0] wdata,
    input wire re, slot,
    input wire [5:0] k_group,
    input wire [3:0] step,
    output wire [1151:0] words
);
    wire [287:0] addr;
    panel_addr panels(.slot(slot), .k_group(k_group), .step(step), .addresses(addr));

    // Code lanes 0 and 9 start a set of eight adjacent logical lines.
    // Their physical row bits [3:1] are zero. Replace only those three bits.
    wire [4:0] key = addr[4:0];
    wire [10:0] code_a  = addr[     5 +: 11];
    wire [10:0] code_b  = addr[ 9*16+5 +: 11];
    wire [10:0] scale_a = addr[ 8*16+5 +: 11];
    wire [10:0] scale_b = addr[17*16+5 +: 11];
    wire [63:0] route [0:5][0:31];
    reg [4:0] key_q;
    always @(posedge clk)
        if (re) key_q <= key;

    genvar b;
    generate for (b=0; b<32; b=b+1) begin: banks
        localparam [4:0] BANK = b;
        // Undo the XOR locally. Select one of two code or two scale bases.
        wire [4:0] mask = BANK ^ key;
        wire [10:0] code = mask[3] ? code_b : code_a;
        wire [10:0] scale = mask[0] ? scale_b : scale_a;
        wire [10:0] row = mask[4] ? scale : {code[10:4],mask[2:0],code[0]};
        wire read_en = re && (mask < 5'd18);
        wire write_en = we && (waddr[4:0] == BANK);
        reg [63:0] mem [0:2047];
        reg [63:0] data_q;
        always @(posedge clk) begin
            if (read_en) data_q <= mem[row];
            if (write_en) mem[waddr[15:5]] <= wdata;
        end
        assign route[0][b] = data_q;
    end endgenerate

    // Reverse the bank permutation with five layers of 2:1 switches.
    // Work MSB first. Masks 18..31 are not connected to the output, so the
    // live output counts per layer are 32, 24, 20, 18, 18 respectively.
    genvar d, j;
    generate for (d=0; d<5; d=d+1) begin: levels
        localparam integer DIST = 1 << (4-d);
        localparam integer LIVE = 16 + (DIST > 2 ? DIST : 2);
        for (j=0; j<LIVE; j=j+1) begin: switches
            assign route[d+1][j] = key_q[4-d] ?
                route[d][j ^ DIST] : route[d][j];
        end
    end endgenerate

    // Panel A codes, A scales, panel B codes, B scales (low to high).
    genvar lane;
    generate for (lane=0; lane<18; lane=lane+1) begin: pack
        localparam integer IDX = (lane%9==8) ? 16+lane/9 : lane-lane/9;
        assign words[64*lane +: 64] = route[5][IDX];
    end endgenerate
endmodule
`default_nettype wire
