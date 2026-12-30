`timescale 1ns/1ps
`default_nettype none
// One PE with four interleaved tiles. Issue order per K block:
// phase = 0..15, then page = 0..3 within each phase. Bubbles are allowed.
// The first row band on page 0 loads W; all other issues use local words.
module xpe_replay(
    input wire clk, rst, issue, first, useful,
    input wire [1:0] page, read_page,
    input wire [3:0] phase, read_phase,
    input wire [63:0] a, w,
    input wire [7:0] sa, sw,
    output wire [31:0] value,
    output wire fault, weight_take
);
    reg [71:0] bank [0:3];
    reg [3:0] present;
    wire [1:0] band = phase[1:0];
    assign weight_take = !rst && issue && page == 0 && phase[3:2] == 0;
    wire [71:0] weight = weight_take ? {sw,w} : bank[band];
    wire available = weight_take || present[band];
    always @(posedge clk) begin
        if (rst) present <= 0;
        else if (weight_take) begin
            bank[band] <= {sw,w};
            if (band == 0) present <= 4'b0001;
            else present[band] <= 1;
        end
    end
    wire enabled = useful && available;
    wire ready, valid, bad;
    wire [31:0] term;
    fp4_lane dot(.clk(clk), .rst(rst), .in_valid(issue), .in_ready(ready),
        .a(enabled ? a : 64'b0), .b(enabled ? weight[63:0] : 64'b0),
        .scale_a(enabled ? sa : 8'b0), .scale_b(enabled ? weight[71:64] : 8'b0),
        .out_valid(valid), .out_ready(1'b1), .invalid(bad), .fp32_bits(term));

    reg [7:0] tags [0:4];
    reg [31:0] sums [0:63];
    wire [5:0] slot = tags[4][5:0];
    wire [31:0] before_sum = tags[4][6] ? 32'b0 : sums[slot];
    wire [31:0] after_sum;
    xadd_pipe sum(.clk(clk), .a(before_sum), .b(term), .y(after_sum));
    reg [3:0] valid_pipe;
    reg [5:0] dst [0:3];
    assign value = sums[{read_page,read_phase}];
    assign fault = (valid && tags[4][7] && bad) ||
                   (!rst && issue && (!ready || (useful && !available)));
    integer t;
    always @(posedge clk) begin
        tags[0] <= {enabled,first,page,phase};
        for (t=1; t<5; t=t+1) tags[t] <= tags[t-1];
        valid_pipe <= rst ? 0 : {valid_pipe[2:0],valid && tags[4][7]};
        dst[0] <= slot;
        for (t=1; t<4; t=t+1) dst[t] <= dst[t-1];
        if (!rst && valid_pipe[3]) sums[dst[3]] <= after_sum;
    end
endmodule
`default_nettype wire
