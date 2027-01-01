// Four independent FP32 recurrence streams. The result sink must always accept.
// This is an alternative to shared accumulators, not the Q2 production fabric.
module m12_feedback (
    input clk, reset, in_valid,
    output in_ready,
    input [1:0] stream_id,
    input [15:0] a, b,
    output out_valid,
    output reg [1:0] out_id,
    output [31:0] result,
    output [3:0] flags
);
    reg [31:0] sums [0:3];
    reg [1:0] t0, t1, t2;
    reg [2:0] busy;
    // The fourth stage is a registered forwarding source.
    wire conflict = (busy[0] && t0==stream_id) ||
                    (busy[1] && t1==stream_id) ||
                    (busy[2] && t2==stream_id);
    assign in_ready = !reset && !conflict;
    wire accept = in_valid && in_ready;
    wire bypass = out_valid && out_id==stream_id;
    wire [31:0] addend = bypass ? result : sums[stream_id];
    m12_bf16_mac math (.clk(clk), .reset(reset), .in_valid(accept),
        .a(a), .b(b), .c(addend), .out_valid(out_valid), .result(result), .flags(flags));
    integer i;
    always @(posedge clk) begin
        if (reset) begin
            busy <= 0;
            for (i=0;i<4;i=i+1) sums[i] <= 0;
        end else begin
            if (out_valid) sums[out_id] <= result;
            busy <= {busy[1:0],accept};
        end
        t0 <= stream_id;
        t1 <= t0;
        t2 <= t1;
        out_id <= t2;
    end
endmodule
