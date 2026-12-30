`timescale 1ns/1ps
`default_nettype none

// One request at a time, eight destinations. Device i occupies bit i of
// each mask and load_words[16*i +: 16]. Lower unsigned loads are better.
module dispatch8 (
    input  wire         clk,
    input  wire         rst,
    input  wire         in_valid,
    output wire         in_ready,
    input  wire [31:0]  request_id,
    input  wire [7:0]   eligible,
    input  wire [7:0]   kv_mask,
    input  wire [127:0] load_words,
    input  wire [7:0]   window,
    output reg          out_valid,
    input  wire         out_ready,
    output reg  [31:0]  out_id,
    output reg  [2:0]   out_index,
    output reg          out_hit,
    output reg  [15:0]  out_load
);
    reg [2:0] cursor;

    // Two balanced unsigned minimum trees. Every key sorts by exclusion,
    // then load, then circular distance from the cursor. 65535 stays legal.
    wire [19:0] any_key [1:15];
    wire [19:0] hit_key [1:15];
    genvar i;
    generate
        for (i = 0; i < 8; i = i+1) begin : leaf
            localparam [2:0] ID = i;
            wire [2:0] distance = ID - cursor;
            wire [18:0] payload = {load_words[16*i +: 16],distance};
            assign any_key[8+i] = {!eligible[i],payload};
            assign hit_key[8+i] = {!(eligible[i] && kv_mask[i]),payload};
        end
        for (i = 1; i < 8; i = i+1) begin : node
            assign any_key[i] = (any_key[2*i] < any_key[2*i+1])
                              ? any_key[2*i] : any_key[2*i+1];
            assign hit_key[i] = (hit_key[2*i] < hit_key[2*i+1])
                              ? hit_key[2*i] : hit_key[2*i+1];
        end
    endgenerate
    wire [16:0] limit = {1'b0,any_key[1][18:3]} + {9'b0,window};
    wire use_hit = !hit_key[1][19] && ({1'b0,hit_key[1][18:3]} <= limit);
    wire [18:0] chosen = use_hit ? hit_key[1][18:0] : any_key[1][18:0];
    wire [2:0] index = cursor + chosen[2:0];

    // A blocked grant is already committed. Only a new acceptance changes
    // the cursor. The consumer may retire the previous grant on that edge.
    wire space = !out_valid || out_ready;
    assign in_ready = !rst && space && (|eligible);
    always @(posedge clk) begin
        if (rst) begin
            cursor <= 0;
            out_valid <= 0;
            out_id <= 0;
            out_index <= 0;
            out_hit <= 0;
            out_load <= 0;
        end else if (space) begin
            out_valid <= in_valid && in_ready;
            if (in_valid && in_ready) begin
                out_id <= request_id;
                out_index <= index;
                out_hit <= use_hit;
                out_load <= chosen[18:3];
                cursor <= index + 3'd1;
            end
        end
    end
endmodule

`default_nettype wire
