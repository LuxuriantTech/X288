`timescale 1ns/1ps
`default_nettype none

// Independent A and B write enables. Simultaneous reads observe old data.
// The two directions have independent addresses and can use different slots.
module xsram_wide(
    input wire clk, we_a, we_b, wslot,
    input wire [5:0] wgroup,
    input wire [3:0] wstep,
    input wire [1151:0] wwords,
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

    wire [287:0] wa;
    panel_addr writer(.slot(wslot), .k_group(wgroup), .step(wstep), .addresses(wa));
    wire [4:0] wkey = wa[4:0];
    wire [10:0] wcode_a  = wa[     5 +: 11];
    wire [10:0] wcode_b  = wa[ 9*16+5 +: 11];
    wire [10:0] wscale_a = wa[ 8*16+5 +: 11];
    wire [10:0] wscale_b = wa[17*16+5 +: 11];

    // Codes have masks 0..15. XOR the low four key bits with 16 words
    // and share these 16 results between the upper and lower bank halves.
    wire [63:0] codes [0:4][0:15];
    genvar q;
    generate for (q=0; q<16; q=q+1) begin: unpack
        assign codes[0][q] = wwords[64*(q+q/8) +: 64];
    end endgenerate
    genvar wd, p;
    generate for (wd=0; wd<4; wd=wd+1) begin: write_levels
        for (p=0; p<16; p=p+1) begin: switches
            assign codes[wd+1][p] = wkey[wd] ?
                codes[wd][p ^ (1<<wd)] : codes[wd][p];
        end
    end endgenerate
    // For masks 16 and 17, only bit zero selects the scale word.
    wire [63:0] even_scale = wkey[0] ? wwords[17*64 +: 64] : wwords[8*64 +: 64];
    wire [63:0] odd_scale  = wkey[0] ? wwords[8*64 +: 64] : wwords[17*64 +: 64];

    genvar b;
    generate for (b=0; b<32; b=b+1) begin: banks
        localparam [4:0] BANK = b;
        // Undo the XOR locally. Select one of two code or two scale bases.
        wire [4:0] mask = BANK ^ key;
        wire [10:0] code = mask[3] ? code_b : code_a;
        wire [10:0] scale = mask[0] ? scale_b : scale_a;
        wire [10:0] row = mask[4] ? scale : {code[10:4],mask[2:0],code[0]};
        wire read_en = re && (mask < 5'd18);
        wire [4:0] wmask = BANK ^ wkey;
        wire [10:0] wcode = wmask[3] ? wcode_b : wcode_a;
        wire [10:0] wscale = wmask[0] ? wscale_b : wscale_a;
        wire [10:0] wrow = wmask[4] ? wscale : {wcode[10:4],wmask[2:0],wcode[0]};
        wire is_b = wmask[4] ? wmask[0] : wmask[3];
        wire write_en = (wmask < 5'd18) && (is_b ? we_b : we_a);
        wire [63:0] write_data = wmask[4] ? (BANK[0] ? odd_scale : even_scale) :
                                 codes[4][b%16];
        reg [63:0] mem [0:2047];
        reg [63:0] data_q;
        always @(posedge clk) begin
            if (read_en) data_q <= mem[row];
            if (write_en) mem[wrow] <= write_data;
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
