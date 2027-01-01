// SPDX-License-Identifier: Apache-2.0
// One fixed frame per synchronous reset. The slot supports simultaneous
// write and refill. Blocking input on the final pending write avoids overrun.
`timescale 1ns/10ps
module m12_loader #(
    parameter integer WORDS = 2112  // valid range 1..4096
) (
    input wire clk, reset,
    input wire in_valid,
    output wire in_ready,
    input wire [31:0] in_data,
    input wire in_last,
    output wire wr_valid,
    input wire wr_ready,
    output reg [11:0] wr_addr,
    output reg [31:0] wr_data,
    output reg done, fault
);
    localparam [11:0] LAST = WORDS - 1;
    reg [11:0] next_addr;
    reg full;
    assign wr_valid = full && !reset;
    assign in_ready = !reset && !done && !fault &&
                      (!full || (wr_ready && wr_addr != LAST));

    always @(posedge clk) begin
        if (reset) begin
            next_addr <= 12'd0;
            full <= 1'b0;
            done <= 1'b0;
            fault <= 1'b0;
            wr_addr <= 12'd0;
            wr_data <= 32'd0;
        end else begin
            if (wr_valid && wr_ready) begin
                full <= 1'b0;
                if (wr_addr == LAST)
                    done <= 1'b1;
            end
            if (in_valid && in_ready) begin
                if (in_last != (next_addr == LAST)) begin
                    // Reject the offending word. Prior writes are not rolled back.
                    fault <= 1'b1;
                end else begin
                    full <= 1'b1;
                    wr_addr <= next_addr;
                    wr_data <= in_data;
                    next_addr <= next_addr + 12'd1;
                end
            end
        end
    end
endmodule
