`timescale 1ns/1ps
`default_nettype none

// 128-byte beats -> 102-byte heads. All bytes beyond in_bytes must be zero.
// A bad length or bad padding aborts the current series with one
// error token. Already emitted heads cannot be recalled.
module kv_unpack (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [1023:0] in_data,
    input wire [7:0] in_bytes,
    input wire in_last,
    output reg out_valid,
    input wire out_ready,
    output reg [815:0] out_head,
    output reg out_last,
    output reg out_error
);
    reg [1007:0] tail;
    reg [5:0] count;
    reg end_seen;
    wire space = !out_valid || out_ready;
    wire stored_head = count >= 51;
    assign in_ready = !rst && space && !stored_head;
    wire [7:0] total = {2'b0,count} + {1'b0,in_bytes[7:1]};
    wire [63:0] bad_pad;
    genvar j;
    generate
        for (j = 0; j < 64; j = j+1) begin : padding
            assign bad_pad[j] = (in_bytes <= 2*j) && (|in_data[16*j +: 16]);
        end
    endgenerate
    wire bad = in_last ? (in_bytes > 128 || in_bytes[0] ||
                           (|bad_pad) || (total != 51 && total != 102)) : (in_bytes != 128);
    // At most 50 old words and 64 new ones. Non-final input beats are
    // always full, so every unused bit in the incoming tail is zero.
    wire [1823:0] joined = ({800'b0,in_data} << {count,4'b0}) |
                           {816'b0,tail};
    always @(posedge clk) begin
        if (rst) begin
            count <= 0;
            tail <= 0;
            end_seen <= 0;
            out_valid <= 0;
        end else if (space) begin
            out_valid <= stored_head || in_valid;
            if (stored_head) begin
                out_head <= tail[815:0];
                out_error <= 0;
                out_last <= end_seen;
                count <= count - 6'd51;
                tail <= end_seen ? 1008'b0 : {816'b0,tail[1007:816]};
                end_seen <= 0;
            end else if (in_valid) begin
                out_head <= bad ? 816'b0 : joined[815:0];
                out_error <= bad;
                out_last <= bad || (in_last && total == 51);
                if (bad || (in_last && total == 51)) begin
                    count <= 0;
                    tail <= 0;
                    end_seen <= 0;
                end else begin
                    count <= total[5:0] - 6'd51;
                    tail <= joined[1823:816];
                    end_seen <= in_last;
                end
            end
        end
    end
endmodule

`default_nettype wire
