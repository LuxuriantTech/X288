`timescale 1ns/1ps
`default_nettype none

// Interleave eight independent encoders. Both pointers advance strictly
// on handshakes, so a held output never permits a younger head to overtake.
module kv_encode8 (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [2047:0] in_values,
    input wire in_last,
    output wire out_valid,
    input wire out_ready,
    output wire [815:0] out_head,
    output wire out_last, out_error
);
    reg [2:0] insert, remove;
    wire [7:0] ready, valid, last, error;
    wire [815:0] encoded [0:7];
    genvar i;
    generate
        for (i=0;i<8;i=i+1) begin : units
            kv_encode encoder (.clk(clk), .rst(rst),
                .in_valid(in_valid && insert==i), .in_ready(ready[i]),
                .in_values(in_values), .in_last(in_last),
                .out_valid(valid[i]), .out_ready(out_ready && remove==i),
                .out_head(encoded[i]), .out_last(last[i]), .out_error(error[i]));
        end
    endgenerate
    assign in_ready = ready[insert];
    assign out_valid = valid[remove];
    assign out_head = encoded[remove];
    assign out_last = last[remove];
    assign out_error = error[remove];
    always @(posedge clk) begin
        if (rst) begin
            insert <= 0;
            remove <= 0;
        end else begin
            if (in_valid && in_ready) insert <= insert+3'd1;
            if (out_valid && out_ready) remove <= remove+3'd1;
        end
    end
endmodule

`default_nettype wire
