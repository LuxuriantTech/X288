`timescale 1ns/1ps
`default_nettype none

// One row, four V components. Reuses ../softmax/softmax16.sv unmodified.
// The score source performs both passes. V is an independent ordered stream
// with one beat per replayed group, including groups with no active keys.
module attention_value (
    input wire clk, rst,
    input wire cfg_valid,
    output wire cfg_ready,
    input wire [3:0] cfg_frac,
    input wire cfg_causal,
    input wire [23:0] cfg_query,
    input wire in_valid,
    output wire in_ready, replay,
    input wire [255:0] in_scores,
    input wire [15:0] in_keep,
    input wire in_last,
    input wire v_valid,
    output wire v_ready,
    input wire [511:0] v_data,
    input wire v_last,
    output reg out_valid,
    input wire out_ready,
    output wire [63:0] out_values,
    output reg [54:0] out_denominator,
    output reg out_empty, out_error
);
    reg busy;
    wire sm_cfg_ready, sm_valid, sm_last, sm_empty, sm_error;
    wire [495:0] weights;
    wire [54:0] running_sum;
    assign cfg_ready = !busy && sm_cfg_ready;
    wire start = cfg_valid && cfg_ready;
    wire consume = busy && !rst;
    assign v_ready = consume && sm_valid;
    wire take = v_valid && v_ready;
    softmax16 probabilities (
        .clk(clk), .rst(rst), .cfg_valid(cfg_valid && !busy), .cfg_ready(sm_cfg_ready),
        .cfg_frac(cfg_frac), .cfg_causal(cfg_causal), .cfg_query(cfg_query),
        .in_valid(in_valid), .in_ready(in_ready), .replay(replay),
        .in_scores(in_scores), .in_keep(in_keep), .in_last(in_last),
        .out_valid(sm_valid), .out_ready(consume && v_valid),
        .out_weights(weights), .out_keep(), .out_sum(running_sum), .out_max(),
        .out_empty(sm_empty), .out_last(sm_last), .out_error(sm_error)
    );

    reg [2:0] valid, final_beat;
    reg [4:0] remaining;
    reg [69:0] trial_den;
    wire launch = valid[2] && final_beat[2];
    wire divide = remaining != 0;
    wire finish = remaining == 1;
    wire suppress = out_error || out_empty;
    genvar c, k;
    generate
        for (c=0;c<4;c=c+1) begin : column
            wire [127:0] values;
            for (k=0;k<16;k=k+1) begin : key
                assign values[8*k +: 8] = v_data[32*k + 8*c +: 8];
            end
            value_lane arithmetic (
                .clk(clk), .clear(rst || start), .take(take), .accumulate(valid[2]),
                .weights(weights), .values(values), .launch(launch), .divide(divide),
                .finish(finish), .suppress(suppress), .denominator(out_denominator),
                .trial_den(trial_den), .result(out_values[16*c +: 16])
            );
        end
    endgenerate

    always @(posedge clk) begin
        if (rst || start) begin
            busy <= !rst;
            valid <= 0;
            final_beat <= 0;
            remaining <= 0;
            out_valid <= 0;
            out_denominator <= 0;
            out_empty <= 0;
            out_error <= 0;
        end else begin
            valid <= {valid[1:0],take};
            final_beat <= {final_beat[1:0],sm_last};
            if (take) begin
                if (sm_error || (v_last != sm_last) || (sm_last && !sm_empty && running_sum==0))
                    out_error <= 1;
                if (sm_last) begin
                    out_empty <= sm_empty;
                    out_denominator <= running_sum;
                end
            end
            if (launch) begin
                remaining <= 5'd16;
                trial_den <= {out_denominator,15'b0};
            end else if (divide) begin
                remaining <= remaining-5'd1;
                trial_den <= trial_den >> 1;
                if (finish) out_valid <= 1;
            end
            if (out_valid && out_ready) begin
                busy <= 0;
                out_valid <= 0;
            end
        end
    end
endmodule

`default_nettype wire
