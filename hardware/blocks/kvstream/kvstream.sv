`timescale 1ns/1ps
`default_nettype none

// Two independent channels. The memory/controller connecting write and
// read traffic is external. No scale estimation or quantization on write.
module kvstream (
    input wire clk, rst,
    input wire head_valid,
    output wire head_ready,
    input wire [815:0] head_data,
    input wire head_last,
    output wire wr_valid,
    input wire wr_ready,
    output wire [1023:0] wr_data,
    output wire [7:0] wr_bytes,
    output wire wr_last,
    input wire rd_valid,
    output wire rd_ready,
    input wire [1023:0] rd_data,
    input wire [7:0] rd_bytes,
    input wire rd_last,
    output wire vec_valid,
    input wire vec_ready,
    output wire [4095:0] vec_data,
    output wire vec_last, vec_error
);
    kv_pack writer (
        .clk(clk), .rst(rst), .in_valid(head_valid), .in_ready(head_ready),
        .in_head(head_data), .in_last(head_last), .out_valid(wr_valid),
        .out_ready(wr_ready), .out_data(wr_data), .out_bytes(wr_bytes), .out_last(wr_last)
    );
    wire unpack_valid, unpack_ready, unpack_last, unpack_error;
    wire [815:0] unpack_head;
    kv_unpack reader (
        .clk(clk), .rst(rst), .in_valid(rd_valid), .in_ready(rd_ready),
        .in_data(rd_data), .in_bytes(rd_bytes), .in_last(rd_last),
        .out_valid(unpack_valid), .out_ready(unpack_ready), .out_head(unpack_head),
        .out_last(unpack_last), .out_error(unpack_error)
    );
    kv_decode decoder (
        .clk(clk), .rst(rst), .in_valid(unpack_valid), .in_ready(unpack_ready),
        .in_head(unpack_head), .in_last(unpack_last), .in_error(unpack_error),
        .out_valid(vec_valid), .out_ready(vec_ready), .out_values(vec_data),
        .out_last(vec_last), .out_error(vec_error)
    );
endmodule

`default_nettype wire
