`timescale 1ns/1ps
`default_nettype none
// Eight local clusters. Either four disjoint pairs, or a single balanced
// tree. Every node rounds to nearest binary32, ties to even.
// Inputs are cluster-major, lanes increasing from the least significant bits.
// Pair outputs: 0+1, 2+3, 4+5, 6+7. Tree outputs use port 0; unused ports read zero.
module x288_combine #(
    parameter integer LANES=8
)(
    input wire clk, input wire reset_n,
    input wire valid_i, output wire ready_i, input wire [15:0] tag_i,
    input wire eight_i, input wire [8*LANES*32-1:0] data_i,
    output wire valid_o, input wire ready_o, output wire [15:0] tag_o,
    output wire eight_o, output wire [4*LANES*32-1:0] data_o
);
    localparam integer B=32*LANES;
    localparam integer DEPTH=16;
    localparam integer LAT=12;
    wire [4*B-1:0] pairs;
    wire [2*B-1:0] groups;
    wire [B-1:0] combined;
    reg [4*B-1:0] lag [0:7];
    reg [LAT-1:0] active, mode;
    reg [15:0] tags [0:LAT-1];
    // Downstream reservations are created on acceptance, so the adders
    // need no clock gating when the consumer stalls. One slot per beat.
    reg [4*B+16:0] fifo [0:DEPTH-1];
    reg [3:0] head, tail;
    reg [4:0] count, reserved;
    assign valid_o = reset_n && count!=0;
    wire take=ready_o && valid_o;
    assign ready_i = reset_n && (reserved < 5'd16 || take);
    wire accept=valid_i && ready_i;
    wire push=active[LAT-1];
    assign {eight_o,tag_o,data_o}=fifo[head];
    genvar i,j;
    generate for(i=0;i<LANES;i=i+1) begin: lanes
        for(j=0;j<4;j=j+1) begin: level1
            xadd_pipe e1(.clk(clk), .a(data_i[2*j*B+i*32+:32]),
                .b(data_i[(2*j+1)*B+i*32+:32]), .y(pairs[j*B+i*32+:32]));
        end
        for(j=0;j<2;j=j+1) begin: level2
            xadd_pipe e2(.clk(clk), .a(pairs[2*j*B+i*32+:32]),
                .b(pairs[(2*j+1)*B+i*32+:32]), .y(groups[j*B+i*32+:32]));
        end
        xadd_pipe e3(.clk(clk), .a(groups[i*32+:32]),
            .b(groups[B+i*32+:32]), .y(combined[i*32+:32]));
    end endgenerate
    integer k;
    always @(posedge clk) begin
        lag[0]<=pairs;
        for(k=1;k<8;k=k+1) lag[k]<=lag[k-1];
        mode<={mode[LAT-2:0],eight_i};
        tags[0]<=tag_i;
        for(k=1;k<LAT;k=k+1) tags[k]<=tags[k-1];
        if (!reset_n) begin
            active<=0; head<=0; tail<=0; count<=0; reserved<=0;
        end else begin
            active<={active[LAT-2:0],accept};
            if (push) begin
                fifo[tail]<={mode[LAT-1],tags[LAT-1],
                        mode[LAT-1] ? {{3*B{1'b0}},combined} : lag[7]};
                tail<=tail+1'b1;
            end
            if (take) head<=head+1'b1;
            case ({push,take})
                2'b10: count<=count+1'b1;
                2'b01: count<=count-1'b1;
                default: count<=count;
            endcase
            case ({accept,take})
                2'b10: reserved<=reserved+1'b1;
                2'b01: reserved<=reserved-1'b1;
                default: reserved<=reserved;
            endcase
        end
    end
endmodule
`default_nettype wire
