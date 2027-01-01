// One signed INT8 dot product per descriptor. Sources are arrays of packed
// 8-byte beats. Store a signed, sign-extended 64-bit result after the last MAC.
module m12_dot (
    input wire clk, reset, cmd_valid,
    output wire cmd_ready,
    input wire [40:0] cmd_a, cmd_b, cmd_dst,
    input wire [15:0] cmd_beats,
    output wire done_valid,
    input wire done_ready,
    output reg [1:0] status,

    output wire req_valid, req_write,
    input wire req_ready,
    output wire [40:0] req_addr,
    output wire [63:0] req_wdata,
    input wire rsp_valid, rsp_error,
    output wire rsp_ready,
    input wire [63:0] rsp_rdata
);
    localparam [41:0] LIMIT = 42'd576000000000;
    localparam [2:0] IDLE=0, READ_A=1, WAIT_A=2, READ_B=3, WAIT_B=4,
                     STORE=5, WAIT_STORE=6, DONE=7;
    reg [2:0] state;
    reg [40:0] a, b, dst;
    reg [15:0] left;
    reg [63:0] lhs;
    reg signed [34:0] accum;
    wire [41:0] length = {23'b0, cmd_beats, 3'b0};
    wire invalid = (cmd_beats == 0) || (|cmd_a[2:0]) || (|cmd_b[2:0]) ||
                   (|cmd_dst[2:0]) || ({1'b0,cmd_a} + length > LIMIT) ||
                   ({1'b0,cmd_b} + length > LIMIT) ||
                   ({1'b0,cmd_dst} + 42'd8 > LIMIT);
    assign cmd_ready = !reset && state == IDLE;
    assign done_valid = !reset && state == DONE;
    assign req_valid = !reset && (state == READ_A || state == READ_B || state == STORE);
    assign req_write = state == STORE;
    assign req_addr = state == READ_A ? a : state == READ_B ? b : dst;
    assign req_wdata = {{29{accum[34]}}, accum};
    assign rsp_ready = !reset && (state == WAIT_A || state == WAIT_B || state == WAIT_STORE);

    wire signed [15:0] product [0:7];
    wire signed [16:0] pair [0:3];
    wire signed [17:0] half [0:1];
    genvar i;
    generate
        for (i=0; i<8; i=i+1) begin: lanes
            wire signed [7:0] x = lhs[i*8 +: 8];
            wire signed [7:0] y = rsp_rdata[i*8 +: 8];
            assign product[i] = x * y;
        end
        for (i=0; i<4; i=i+1) begin: sum2
            assign pair[i] = product[2*i] + product[2*i+1];
        end
        for (i=0; i<2; i=i+1) begin: sum4
            assign half[i] = pair[2*i] + pair[2*i+1];
        end
    endgenerate
    wire signed [18:0] subtotal = half[0] + half[1];
    always @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            status <= 0;
            a <= 0; b <= 0; dst <= 0; left <= 0; lhs <= 0; accum <= 0;
        end else if (rsp_valid && rsp_ready && rsp_error) begin
            status <= 2;
            state <= DONE;
        end else case (state)
            IDLE: if (cmd_valid) begin
                a <= cmd_a; b <= cmd_b; dst <= cmd_dst;
                left <= cmd_beats; accum <= 0;
                status <= invalid ? 1 : 0;
                state <= invalid ? DONE : READ_A;
            end
            READ_A: if (req_ready) state <= WAIT_A;
            WAIT_A: if (rsp_valid) begin lhs <= rsp_rdata; state <= READ_B; end
            READ_B: if (req_ready) state <= WAIT_B;
            WAIT_B: if (rsp_valid) begin
                accum <= accum + subtotal;
                left <= left - 1'b1;
                a <= a + 8;
                b <= b + 8;
                state <= left == 1 ? STORE : READ_A;
            end
            STORE: if (req_ready) state <= WAIT_STORE;
            WAIT_STORE: if (rsp_valid) state <= DONE;
            DONE: if (done_ready) state <= IDLE;
            default: begin state <= DONE; status <= 2; end
        endcase
    end
endmodule

module m12_gemv (
    input wire clk, reset,
    input wire [3:0] cmd_valid,
    output wire [3:0] cmd_ready,
    input wire [163:0] cmd_a, cmd_b, cmd_dst,
    input wire [63:0] cmd_beats,
    output wire [3:0] done_valid,
    input wire [3:0] done_ready,
    output wire [7:0] status,

    output wire [11:0] bank_valid, bank_write,
    input  wire [11:0] bank_ready,
    output wire [431:0] bank_addr,
    output wire [767:0] bank_wdata,
    input  wire [11:0] ret_valid, ret_error,
    output wire [11:0] ret_ready,
    input  wire [767:0] ret_rdata
);
    wire [3:0] req_valid, req_ready, req_write, rsp_valid, rsp_ready, rsp_error;
    wire [163:0] req_addr;
    wire [255:0] req_wdata, rsp_rdata;
    genvar i;
    generate for (i=0; i<4; i=i+1) begin: cores
        m12_dot dot (
            .clk(clk), .reset(reset), .cmd_valid(cmd_valid[i]), .cmd_ready(cmd_ready[i]),
            .cmd_a(cmd_a[i*41 +: 41]), .cmd_b(cmd_b[i*41 +: 41]),
            .cmd_dst(cmd_dst[i*41 +: 41]), .cmd_beats(cmd_beats[i*16 +: 16]),
            .done_valid(done_valid[i]), .done_ready(done_ready[i]), .status(status[i*2 +: 2]),
            .req_valid(req_valid[i]), .req_ready(req_ready[i]), .req_write(req_write[i]),
            .req_addr(req_addr[i*41 +: 41]), .req_wdata(req_wdata[i*64 +: 64]),
            .rsp_valid(rsp_valid[i]), .rsp_ready(rsp_ready[i]), .rsp_error(rsp_error[i]),
            .rsp_rdata(rsp_rdata[i*64 +: 64])
        );
    end endgenerate
    m12_fabric fabric (.*);
endmodule
