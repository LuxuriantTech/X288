`timescale 1ns/1ps
`default_nettype none

// Two-pass, externally replayed softmax numerator and denominator.
// One row contains at most 2^24 positions. Bit 0 denotes the first key.
module softmax16 (
    input wire clk, rst,
    input wire cfg_valid,
    output wire cfg_ready,
    input wire [3:0] cfg_frac,
    input wire cfg_causal,
    input wire [23:0] cfg_query,
    input wire in_valid,
    output wire in_ready,
    output wire replay,
    input wire [255:0] in_scores,
    input wire [15:0] in_keep,
    input wire in_last,
    output wire out_valid,
    input wire out_ready,
    output wire [495:0] out_weights,
    output wire [15:0] out_keep,
    output reg [54:0] out_sum,
    output wire signed [15:0] out_max,
    output wire out_empty, out_last, out_error
);
    localparam [1:0] IDLE=0, MAXIMUM=1, EXPONENTS=2, DRAIN=3;
    reg [1:0] state;
    reg [3:0] frac;
    reg causal, nonempty;
    reg [23:0] query;
    reg [19:0] group_idx, last_group;
    reg signed [15:0] maximum;
    reg [6:0] valid, last, error;
    reg [15:0] keep_pipe [0:6];
    wire advance = !valid[6] || out_ready;
    assign cfg_ready = !rst && state == IDLE;
    assign replay = state == EXPONENTS;
    assign in_ready = !rst && (state == MAXIMUM || (replay && advance));
    wire take = in_ready && in_valid;
    wire final_group = group_idx == last_group;
    wire last_position = &group_idx;
    assign out_valid = valid[6];
    assign out_last = last[6];
    assign out_error = error[6];
    assign out_keep = keep_pipe[6];
    assign out_empty = !nonempty;
    assign out_max = nonempty ? maximum : 16'sd0;

    wire [15:0] active;
    wire signed [15:0] tree [1:31];
    wire [30:0] w [0:15];
    reg [30:0] w5 [0:15], w6 [0:15], w7 [0:15];
    reg [32:0] sum4 [0:3];
    reg [34:0] sum16;
    genvar i;
    generate
        for (i=0;i<16;i=i+1) begin : lane
            localparam [3:0] LANE = i;
            wire signed [15:0] score = in_scores[16*i +: 16];
            assign active[i] = in_keep[i] && (!causal || {group_idx,LANE} <= query);
            assign tree[16+i] = active[i] ? score : 16'sh8000;
            // Difference lies in [0,65535] for a correctly replayed row.
            wire [15:0] delta = maximum - score;
            negexp approximation (.clk(clk), .advance(advance), .delta(delta),
                .frac_bits(frac), .keep(active[i]), .weight(w[i]));
            always @(posedge clk) if (advance) begin
                w5[i] <= w[i];
                w6[i] <= w5[i];
                w7[i] <= w6[i];
            end
            assign out_weights[31*i +: 31] = w7[i];
        end
        for (i=1;i<16;i=i+1) begin : maximum_tree
            assign tree[i] = $signed(tree[2*i]) > $signed(tree[2*i+1]) ?
                             tree[2*i] : tree[2*i+1];
        end
        for (i=0;i<4;i=i+1) begin : add4
            always @(posedge clk) if (advance)
                sum4[i] <= (w[4*i]+w[4*i+1]) + (w[4*i+2]+w[4*i+3]);
        end
    endgenerate
    always @(posedge clk) if (advance)
        sum16 <= (sum4[0]+sum4[1]) + (sum4[2]+sum4[3]);

    integer k;
    always @(posedge clk) begin
        if (rst) begin
            state <= IDLE;
            valid <= 0;
            out_sum <= 0;
            nonempty <= 0;
            group_idx <= 0;
        end else if (cfg_ready && cfg_valid) begin
            state <= MAXIMUM;
            frac <= cfg_frac;
            causal <= cfg_causal;
            query <= cfg_query;
            group_idx <= 0;
            nonempty <= 0;
            maximum <= 16'sh8000;
            valid <= 0;
            out_sum <= 0;
        end else begin
            if (take) begin
                group_idx <= group_idx+20'd1;
                if (state == MAXIMUM) begin
                    if ($signed(tree[1]) > maximum) maximum <= tree[1];
                    nonempty <= nonempty || (|active);
                    if (in_last || last_position) begin
                        group_idx <= 0;
                        last_group <= group_idx;
                        state <= EXPONENTS;
                    end
                end else if (in_last || final_group) state <= DRAIN;
            end
            if (out_valid && out_ready && out_last) state <= IDLE;
            if (advance) begin
                valid <= {valid[5:0],take && replay};
                last <= {last[5:0],in_last || final_group};
                error <= {error[5:0],in_last != final_group};
                keep_pipe[0] <= active;
                for (k=1;k<7;k=k+1) keep_pipe[k] <= keep_pipe[k-1];
                if (valid[5]) out_sum <= out_sum + {20'b0,sum16};
            end
        end
    end
endmodule

`default_nettype wire
