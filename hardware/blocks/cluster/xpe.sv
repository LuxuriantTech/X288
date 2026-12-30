`timescale 1ns/1ps
`default_nettype none
// One PE handles four activation bands by four weight bands. A phase is
// revisited after sixteen issues. The adder reads and replaces one FP32 word.
module xpe #(parameter ISOLATE=2)(
    input wire clk, rst, issue, first, useful,
    input wire [3:0] phase,
    input wire [63:0] a, w,
    input wire [7:0] sa, sw,
    input wire [3:0] read_phase,
    output wire [31:0] value,
    output wire fault
);
    wire zero_ok = (sa==0 && sw<=126) || (sw==0 && sa<=126);
    wire mute = (ISOLATE!=0 && !useful) || (ISOLATE==1 && zero_ok);
    wire valid, bad, ready;
    wire [31:0] term;
    fp4_lane dot(.clk(clk), .rst(rst), .in_valid(issue), .in_ready(ready),
        .a(mute?64'b0:a), .b(mute?64'b0:w),
        .scale_a(mute?8'b0:sa), .scale_b(mute?8'b0:sw),
        .out_valid(valid), .out_ready(1'b1), .invalid(bad), .fp32_bits(term));
    reg [5:0] tags [0:4];
    reg [31:0] sums [0:15];
    integer t;
    wire [3:0] write_phase=tags[4][3:0];
    wire [31:0] before_sum = tags[4][4] ? 32'b0 : sums[write_phase];
    wire [31:0] after_sum;
    // FP32 takes four additional clocks. The next update is 16 clocks later.
    xadd_pipe sum(.clk(clk),.a(before_sum),.b(term),.y(after_sum));
    reg [3:0] valid_pipe;
    reg [3:0] dst [0:3];
    assign fault = (valid && tags[4][5] && bad) || (issue && !ready);
    assign value = sums[read_phase];
    always @(posedge clk) begin
        tags[0] <= {useful,first,phase};
        for(t=1;t<5;t=t+1) tags[t] <= tags[t-1];
        valid_pipe <= rst ? 0 : {valid_pipe[2:0],valid && tags[4][5]};
        dst[0]<=write_phase;
        for(t=1;t<4;t=t+1) dst[t]<=dst[t-1];
        if(!rst && valid_pipe[3]) sums[dst[3]] <= after_sum;
    end
endmodule
`default_nettype wire
