`timescale 1ns/1ps
`default_nettype none

// 102-byte heads -> 128-byte beats. Both sizes are whole 16-bit words.
// Only the last beat may be short. Its most significant unused bytes are zero.
module kv_pack (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [815:0] in_head,
    input wire in_last,
    output reg out_valid,
    input wire out_ready,
    output reg [1023:0] out_data,
    output reg [7:0] out_bytes,
    output reg out_last
);
    reg [1007:0] tail;
    reg [5:0] count;
    reg flush;
    wire space = !out_valid || out_ready;
    assign in_ready = !rst && space && !flush;
    wire [6:0] total = {1'b0,count} + 7'd51;
    wire [1823:0] joined = ({1008'b0,in_head} << {count,4'b0}) |
                           {816'b0,tail};
    always @(posedge clk) begin
        if (rst) begin
            count <= 0;
            tail <= 0;
            flush <= 0;
            out_valid <= 0;
        end else if (space) begin
            out_valid <= 0;
            if (flush) begin
                out_valid <= 1;
                out_last <= 1;
                out_data <= {16'b0,tail};
                out_bytes <= {1'b0,count,1'b0};
                flush <= 0;
                count <= 0;
                tail <= 0;
            end else if (in_valid) begin
                if (total >= 64) begin
                    out_valid <= 1;
                    out_last <= in_last && total == 64;
                    out_data <= joined[1023:0];
                    out_bytes <= 8'd128;
                    flush <= in_last && total != 64;
                    count <= total[5:0];
                    tail <= {208'b0,joined[1823:1024]};
                end else if (in_last) begin
                    out_valid <= 1;
                    out_last <= 1;
                    out_data <= joined[1023:0];
                    out_bytes <= {total,1'b0};
                    count <= 0;
                    tail <= 0;
                end else begin
                    count <= total[5:0];
                    tail <= joined[1007:0];
                end
            end
        end
    end
endmodule

`default_nettype wire
