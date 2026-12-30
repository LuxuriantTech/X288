`timescale 1ns/1ps
`default_nettype none
// Eight real replay4 clusters feeding a single combining tree.
// Input contract: full two-row beats, D a multiple of LANES; an even
// number of rows and a whole number of D columns. Unit post-gain.
// All K slices have the same number of groups on each of the 8 streams.
module x288_island #(
    parameter integer D=32,
    parameter integer LANES=8
)(
    input wire clk, rst,
    input wire cmd_valid, output wire cmd_ready, input wire cmd_eight,
    input wire [9:0] cmd_m, input wire [7:0] cmd_n,
    input wire [6:0] cmd_groups, input wire cmd_resume, cmd_more,
    input wire [7:0] dma_valid, output wire [7:0] dma_ready,
    input wire [9215:0] dma_words,
    output wire valid_o, input wire ready_o,
    output wire eight_o, output wire [15:0] tag_o, output wire [4*LANES*32-1:0] data_o,
    output wire [7:0] done, output wire [7:0] errors, output reg fault
);
    localparam integer B=32*LANES;
    localparam integer PARTS=D/LANES;
    wire [7:0] accept, have;
    wire [8*2*D*32-1:0] data;
    wire [8*2*D-1:0] keep;
    wire [79:0] rows;
    wire [63:0] cols;
    wire [7:0] agree;
    wire [8*B-1:0] portions;
    reg eight;
    reg [$clog2(2*PARTS)-1:0] fragment;
    wire next_ready;
    wire align=(&agree) && (&keep);
    wire send=(&have) && align && !fault;
    wire last_piece=fragment==2*PARTS-1;
    wire retire=next_ready && send && last_piece;
    wire [9:0] row=rows[9:0]+(fragment>=PARTS);
    wire [7:0] col=cols[7:0]+(fragment%PARTS)*LANES;
    wire [15:0] address={row[8:0],col[6:0]};
    wire dimensions=(cmd_m>0 && cmd_m<=16*D && !cmd_m[0] &&
                     cmd_n>0 && cmd_n<=4*D && cmd_n%D==0);
    assign cmd_ready=(&accept) && !fault;
    wire command=cmd_valid && cmd_ready && dimensions;
    integer i;
    always @(posedge clk) begin
        if(rst) begin
            fragment<=0; fault<=0; eight<=0;
        end else begin
            if (command) eight<=cmd_eight;
            if (send && next_ready) fragment<=fragment+1'b1;
            if ((&have && !align) || |errors || (cmd_ready && cmd_valid && !dimensions))
                fault<=1;
        end
    end
    genvar j;
    generate for(j=0;j<8;j=j+1) begin: cores
        replay4_wide #(.D(D),.ROWS(2)) core (
            .clk(clk),.rst(rst),.cmd_valid(command),.cmd_ready(accept[j]),
            .cmd_m(cmd_m),.cmd_n(cmd_n),.cmd_groups(cmd_groups),
            .cmd_resume(cmd_resume),.cmd_more(cmd_more),.cmd_relu(1'b0),
            .cmd_ga(32'h3f800000),.cmd_gw(32'h3f800000),.cmd_bias(32'b0),
            .dma_valid(dma_valid[j]),.dma_ready(dma_ready[j]),
            .dma_words(dma_words[1152*j+:1152]),
            .out_valid(have[j]),.out_ready(retire),.out_data(data[2*D*32*j+:2*D*32]),
            .out_keep(keep[2*D*j+:2*D]),
            .out_row(rows[10*j+:10]),.out_col(cols[8*j+:8]),.done(done[j]),.error(errors[j]),
            .out_last(),.issue_fire(),.take_weights(),.write_a(),.write_a2(),.write_w());
        assign portions[j*B+:B]=data[2*D*32*j+fragment*B+:B];
        assign agree[j]=(rows[10*j+:10]==rows[9:0] && cols[8*j+:8]==cols[7:0]);
    end endgenerate
    x288_combine #(.LANES(LANES)) tree (
        .clk(clk),.reset_n(!rst),.valid_i(send),.ready_i(next_ready),
        .tag_i(address),.eight_i(eight),.data_i(portions),
        .valid_o(valid_o),.ready_o(ready_o),.tag_o(tag_o),.eight_o(eight_o),.data_o(data_o));
endmodule
`default_nettype wire
