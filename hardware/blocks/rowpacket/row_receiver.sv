`timescale 1ns/1ps
`default_nettype none
// Directed fragment of 64 rows. start_i invalidates the slot. The consumer may
// publish it only on commit_o. A fault requires both endpoints to be reset.
// A slot is a bank number at 64 distinct clusters, not a byte address.
// Combinational write port. No pipeline, SRAM macro, ECC or link is inferred.
module row_receiver (
    input wire clk, input wire reset_n,
    input wire start_i, output wire accept_o,
    input wire [15:0] expected_i, input wire [1:0] slot_i,
    input wire valid_i, output wire ready_o,
    input wire [15:0] tag_i, input wire [3:0] keep_i,
    input wire last_i, input wire [8191:0] data_i,
    input wire writable_i,
    output wire write_o, output wire header_o,
    output wire [3:0] stripe_o, output wire [5:0] word_o,
    output wire [8191:0] payload_o,
    output reg [1:0] slot_o, output reg [15:0] tag_o,
    output reg commit_o, output reg fault_o
);
    reg active;
    reg head;
    reg [3:0] stripe;
    reg [5:0] word_index;
    wire final_word = !head && (stripe==4'd15) && (word_index==6'd35);
    wire malformed = (tag_i!=tag_o) || (last_i!=final_word) ||
                     (keep_i!=(head ? 4'b0001 : 4'b1111));
    assign accept_o = reset_n && !active && !fault_o;
    assign ready_o = reset_n && active && writable_i;
    assign write_o = valid_i && ready_o && !malformed;
    assign header_o = head;
    assign stripe_o = stripe;
    assign word_o = word_index;
    // In the header only the low 2,048 bits are connected to gain write ports.
    assign payload_o = data_i;
    always @(posedge clk) begin
        if (!reset_n) begin
            active <= 1'b0;
            head <= 1'b0;
            stripe <= 4'd0;
            word_index <= 6'd0;
            slot_o <= 2'd0;
            tag_o <= 16'd0;
            commit_o <= 1'b0;
            fault_o <= 1'b0;
        end else begin
            commit_o <= 1'b0;
            if (start_i && accept_o) begin
                active <= 1'b1;
                head <= 1'b1;
                stripe <= 4'd0;
                word_index <= 6'd0;
                tag_o <= expected_i;
                slot_o <= slot_i;
            end
            if (valid_i && ready_o) begin
                if (malformed) begin
                    fault_o <= 1'b1;
                    active <= 1'b0;
                end else if (head) begin
                    head <= 1'b0;
                end else if (final_word) begin
                    commit_o <= 1'b1;
                    active <= 1'b0;
                end else if (word_index==6'd35) begin
                    word_index <= 6'd0;
                    stripe <= stripe + 1'b1;
                end else word_index <= word_index + 1'b1;
            end
        end
    end
endmodule
`default_nettype wire
