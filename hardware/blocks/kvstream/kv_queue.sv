`timescale 1ns/1ps
`default_nettype none

// Two-beat elastic bridge for the synchronous transport loop. It absorbs
// the phase difference between packing and unpacking 102-byte records.
module kv_queue (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [1032:0] in_beat,
    output wire out_valid,
    input wire out_ready,
    output wire [1032:0] out_beat
);
    reg [1032:0] slot0, slot1;
    reg wr_ptr, rd_ptr, primed;
    reg [1:0] count;
    // Prime with two beats to avoid a hole at the first phase change.
    // A terminal beat always releases a short series immediately.
    assign out_valid = count != 0 && primed;
    assign in_ready = !rst && (count < 2 || out_ready);
    wire push = in_valid && in_ready;
    wire pop = out_valid && out_ready;
    assign out_beat = rd_ptr ? slot1 : slot0;
    always @(posedge clk) begin
        if (rst) begin
            wr_ptr <= 0;
            rd_ptr <= 0;
            count <= 0;
            primed <= 0;
        end else begin
            if (push && (count != 0 || in_beat[1032])) primed <= 1;
            else if (pop && !push && count == 1) primed <= 0;
            if (push) begin
                if (wr_ptr) slot1 <= in_beat;
                else slot0 <= in_beat;
                wr_ptr <= !wr_ptr;
            end
            if (pop) rd_ptr <= !rd_ptr;
            case ({push,pop})
                2'b10: count <= count+2'd1;
                2'b01: count <= count-2'd1;
                default: count <= count;
            endcase
        end
    end
endmodule

`default_nettype wire
