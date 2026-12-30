`timescale 1ns/1ps
`default_nettype none
// Sender for one fragment of 64 normalized X288 rows on one directed edge.
// A header contains 64 little-endian 32-bit gains. The following 576 beats
// each take word 0..35 of four consecutive rows. The memory port is an
// abstract ordered read interface. Only advance it upon valid and ready.
module row_sender (
    input wire clk, input wire reset_n,
    input wire start_i, output wire accept_o, input wire [15:0] tag_i,
    output wire request_o, output wire header_o,
    output wire [3:0] stripe_o, output wire [5:0] word_o,
    input wire memory_valid_i, input wire [8191:0] memory_data_i,
    output wire memory_ready_o,
    output reg valid_o, input wire ready_i, output reg [15:0] tag_o,
    output reg [3:0] keep_o, output reg last_o, output reg [8191:0] data_o
);
    reg active;
    reg head;
    reg [3:0] stripe;
    reg [5:0] word;
    reg [15:0] tag;
    wire free_slot = !valid_o || ready_i;
    wire end_of_block = !head && stripe == 4'd15 && word == 6'd35;
    assign request_o = reset_n && active;
    assign header_o = head;
    assign stripe_o = stripe;
    assign word_o = word;
    assign accept_o = reset_n && !active && free_slot;
    assign memory_ready_o = request_o && free_slot;
    always @(posedge clk) begin
        if (!reset_n) begin
            active <= 1'b0;
            head <= 1'b0;
            stripe <= 0;
            word <= 0;
            valid_o <= 1'b0;
            keep_o <= 0;
            tag <= 0;
            tag_o <= 0;
            last_o <= 1'b0;
        end else begin
            if (start_i && accept_o) begin
                active <= 1'b1;
                head <= 1'b1;
                stripe <= 0;
                word <= 0;
                tag <= tag_i;
            end
            if (free_slot) begin
                valid_o <= active && memory_valid_i;
                if (active && memory_valid_i) begin
                    tag_o <= tag;
                    last_o <= end_of_block;
                    keep_o <= head ? 4'b0001 : 4'b1111;
                    data_o[2047:0] <= memory_data_i[2047:0];
                    data_o[8191:2048] <= head ? 6144'b0 : memory_data_i[8191:2048];
                    if (head) head <= 1'b0;
                    else if (word == 6'd35) begin
                        if (end_of_block) active <= 1'b0;
                        word <= 0;
                        stripe <= stripe + 1'b1;
                    end else word <= word + 1'b1;
                end
            end
        end
    end
endmodule
`default_nettype wire
