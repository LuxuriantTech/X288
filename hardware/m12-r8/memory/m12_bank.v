`timescale 1ns/10ps
// Three requesters share one synchronous 512-word SRAM. Source 0 uses low bits.
module m12_bank #(parameter FAIR = 1) (
    input clk, reset,
    input [2:0] req_valid, req_write,
    input [26:0] req_addr,
    input [95:0] req_wdata,
    output [2:0] req_ready, rsp_valid,
    output [31:0] rsp_data
);
    reg [1:0] first;
    reg [2:0] grant;
    reg [2:0] owner;
    reg read_q;

    always @* begin
        grant = 3'b000;
        if (!reset) begin
            case (FAIR ? first : 2'd0)
                2'd1: begin
                    if (req_valid[1]) grant = 3'b010;
                    else if (req_valid[2]) grant = 3'b100;
                    else if (req_valid[0]) grant = 3'b001;
                end
                2'd2: begin
                    if (req_valid[2]) grant = 3'b100;
                    else if (req_valid[0]) grant = 3'b001;
                    else if (req_valid[1]) grant = 3'b010;
                end
                default: begin
                    if (req_valid[0]) grant = 3'b001;
                    else if (req_valid[1]) grant = 3'b010;
                    else if (req_valid[2]) grant = 3'b100;
                end
            endcase
        end
    end

    wire active = |grant;
    wire wr = |(grant & req_write);
    wire rd = active & ~wr;
    wire [8:0] addr = grant[0] ? req_addr[8:0] :
                      grant[1] ? req_addr[17:9] : req_addr[26:18];
    wire [31:0] din = grant[0] ? req_wdata[31:0] :
                      grant[1] ? req_wdata[63:32] : req_wdata[95:64];
    wire [31:0] dout;

    always @(posedge clk) begin
        if (reset) begin
            first <= 2'd0;
            owner <= 3'b000;
            read_q <= 1'b0;
        end else begin
            if (FAIR && active)
                first <= grant[0] ? 2'd1 : grant[1] ? 2'd2 : 2'd0;
            owner <= grant;
            read_q <= rd;
        end
    end

    assign req_ready = grant;
    assign rsp_valid = reset ? 3'b000 : owner;
    // The macro already registers DOUT on a read. No extra data stage.
    assign rsp_data = (!reset && read_q) ? dout : 32'd0;

    RM_IHPSG13_1P_512x32_c2_bm_bist u_sram (
        .A_CLK(clk), .A_MEN(active), .A_WEN(wr), .A_REN(rd),
        .A_ADDR(addr), .A_DIN(din), .A_DOUT(dout),
        .A_DLY(1'b1), .A_BM(32'hffffffff),
        .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0),
        .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0), .A_BIST_ADDR(9'd0),
        .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
    );
endmodule
