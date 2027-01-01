// Four descriptor contexts per mixed-precision core, one shared host port.
// R5 configurations use 8 cores (default) or 4 cores for the paired control.
module m12_cluster #(parameter XOR_BANK = 0, parameter CORES = 8) (
    input clk, reset,
    input [4*CORES-1:0] cmd_valid,
    output [4*CORES-1:0] cmd_ready,
    input [320*CORES-1:0] cmd_data,
    output [4*CORES-1:0] done_valid,
    input [4*CORES-1:0] done_ready,
    output [16*CORES-1:0] done_code,
    input host_req_valid, host_req_write,
    input [11:0] host_req_addr,
    input [31:0] host_req_wdata,
    output host_req_ready, host_rsp_valid, host_rsp_error,
    output [31:0] host_rsp_rdata,
    input host_rsp_ready
);
    wire [CORES:0] req_valid, req_write, req_ready, rsp_valid, rsp_ready, rsp_error;
    wire [12*(CORES+1)-1:0] req_addr;
    wire [32*(CORES+1)-1:0] req_wdata, rsp_rdata;
    assign req_valid[CORES] = host_req_valid;
    assign req_write[CORES] = host_req_write;
    assign req_addr[CORES*12+:12] = host_req_addr;
    assign req_wdata[CORES*32+:32] = host_req_wdata;
    assign host_req_ready = req_ready[CORES];
    assign host_rsp_valid = rsp_valid[CORES];
    assign host_rsp_error = rsp_error[CORES];
    assign host_rsp_rdata = rsp_rdata[CORES*32+:32];
    assign rsp_ready[CORES] = host_rsp_ready;

    genvar c;
    generate for (c=0; c<CORES; c=c+1) begin: cores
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

    m12_sram #(.XOR_BANK(XOR_BANK), .PORTS(CORES+1)) storage(
        .clk(clk), .reset(reset),
        .req_valid(req_valid), .req_write(req_write),
        .req_addr(req_addr), .req_wdata(req_wdata), .req_ready(req_ready),
        .rsp_valid(rsp_valid), .rsp_ready(rsp_ready),
        .rsp_error(rsp_error), .rsp_rdata(rsp_rdata));
endmodule
