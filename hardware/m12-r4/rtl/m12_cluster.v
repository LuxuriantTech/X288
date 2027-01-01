// Four mixed-precision R3 cores, 16 independent descriptor lanes and a
// 16 KiB parity-protected scratchpad. No command/data paths outside the ports.
module m12_cluster #(parameter XOR_BANK = 0) (
    input clk, reset,
    input [15:0] cmd_valid,
    output [15:0] cmd_ready,
    input [1279:0] cmd_data,
    output [15:0] done_valid,
    input [15:0] done_ready,
    output [63:0] done_code,
    input host_req_valid, host_req_write,
    input [11:0] host_req_addr,
    input [31:0] host_req_wdata,
    output host_req_ready, host_rsp_valid, host_rsp_error,
    output [31:0] host_rsp_rdata,
    input host_rsp_ready
);
    wire [4:0] req_valid, req_write, req_ready, rsp_valid, rsp_ready, rsp_error;
    wire [59:0] req_addr;
    wire [159:0] req_wdata, rsp_rdata;
    assign req_valid[4] = host_req_valid;
    assign req_write[4] = host_req_write;
    assign req_addr[48+:12] = host_req_addr;
    assign req_wdata[128+:32] = host_req_wdata;
    assign host_req_ready = req_ready[4];
    assign host_rsp_valid = rsp_valid[4];
    assign host_rsp_error = rsp_error[4];
    assign host_rsp_rdata = rsp_rdata[128+:32];
    assign rsp_ready[4] = host_rsp_ready;

    genvar c;
    generate for (c=0; c<4; c=c+1) begin: cores
        m12_quad quad (
            .clk(clk), .reset(reset),
            .cmd_valid(cmd_valid[c*4+:4]), .cmd_ready(cmd_ready[c*4+:4]),
            .cmd_data(cmd_data[c*320+:320]),
            .done_valid(done_valid[c*4+:4]), .done_ready(done_ready[c*4+:4]),
            .done_code(done_code[c*16+:16]),
            .req_valid(req_valid[c]), .req_write(req_write[c]),
            .req_addr(req_addr[c*12+:12]), .req_wdata(req_wdata[c*32+:32]),
            .req_ready(req_ready[c]), .rsp_valid(rsp_valid[c]),
            .rsp_ready(rsp_ready[c]), .rsp_error(rsp_error[c]),
            .rsp_rdata(rsp_rdata[c*32+:32]));
    end endgenerate

    m12_sram #(.XOR_BANK(XOR_BANK)) storage(
        .clk(clk), .reset(reset),
        .req_valid(req_valid), .req_write(req_write),
        .req_addr(req_addr), .req_wdata(req_wdata), .req_ready(req_ready),
        .rsp_valid(rsp_valid), .rsp_ready(rsp_ready),
        .rsp_error(rsp_error), .rsp_rdata(rsp_rdata));
endmodule
