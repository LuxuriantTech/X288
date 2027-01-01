// Single command, single outstanding transfer. All handshakes use rising edges.
module x288_vector #(
    parameter integer S = 3,
    parameter integer C = 48
) (
    input  wire clk, reset,
    input  wire cmd_valid,
    output wire cmd_ready,
    input  wire [1:0] cmd_op,
    input  wire [40:0] cmd_a, cmd_b, cmd_dst,
    input  wire [15:0] cmd_beats,
    input  wire signed [15:0] cmd_scale,
    output wire done_valid,
    input  wire done_ready,
    output reg [1:0] status,

    output wire req_valid,
    input  wire req_ready,
    output wire req_write,
    output wire [40:0] req_addr,
    output wire [4:0] req_stack,
    output wire [35:0] req_local,
    output wire [63:0] req_wdata,
    input  wire rsp_valid,
    output wire rsp_ready,
    input  wire rsp_error,
    input  wire [63:0] rsp_rdata
);
    localparam [41:0] LIMIT = (42'd4 * S * C) << 30;
    localparam [3:0] IDLE=0, READ_A=1, WAIT_A=2, READ_B=3, WAIT_B=4,
                     EXECUTE=5, WRITE=6, WAIT_WR=7, DONE=8;
    reg [3:0] state;
    reg update;
    reg [40:0] a, b, dst;
    reg [15:0] left;
    reg signed [15:0] scale;
    reg [63:0] va, vb, result;
    reg signed [63:0] accum;

    // Widen before checking the exclusive end. Permit exact in-place updates.
    wire [41:0] bytes = {23'd0, cmd_beats, 3'b0};
    wire [41:0] end_a = {1'b0, cmd_a} + bytes;
    wire [41:0] end_b = {1'b0, cmd_b} + bytes;
    wire [41:0] end_d = {1'b0, cmd_dst} + (cmd_op == 0 ? 42'd8 : bytes);
    wire overlap_a = cmd_dst != cmd_a && cmd_dst < end_a && cmd_a < end_d;
    wire overlap_b = cmd_dst != cmd_b && cmd_dst < end_b && cmd_b < end_d;
    wire invalid = cmd_op > 1 || cmd_beats == 0 ||
                   (|cmd_a[2:0]) || (|cmd_b[2:0]) || (|cmd_dst[2:0]) ||
                   end_a > LIMIT || end_b > LIMIT || end_d > LIMIT ||
                   (cmd_op == 1 && (overlap_a || overlap_b));

    assign cmd_ready = !reset && state == IDLE;
    assign done_valid = !reset && state == DONE;
    assign req_write = state == WRITE;
    assign req_addr = state == READ_A ? a : state == READ_B ? b : dst;
    assign req_wdata = result;
    wire legal;
    x288_hbm_map #(.S(S), .C(C)) map(
        .addr(req_addr), .legal(legal), .quadrant(),
        .stack(req_stack), .local_byte(req_local)
    );
    wire issuing = state == READ_A || state == READ_B || state == WRITE;
    assign req_valid = !reset && issuing && legal;
    assign rsp_ready = !reset && (state == WAIT_A || state == WAIT_B || state == WAIT_WR);

    // Share each of the four signed multipliers across both opcodes.
    wire signed [31:0] product [0:3];
    wire [63:0] updated;
    genvar i;
    generate for (i=0; i<4; i=i+1) begin: lanes
        wire signed [15:0] x = va[i*16 +: 16];
        wire signed [15:0] y = vb[i*16 +: 16];
        wire signed [15:0] factor = update ? scale : x;
        assign product[i] = factor * y;
        wire signed [31:0] diff = x - product[i];
        assign updated[i*16 +: 16] = diff > 32767 ? 16'h7fff :
                                     diff < -32768 ? 16'h8000 : diff[15:0];
    end endgenerate
    wire signed [32:0] pair0 = product[0] + product[1];
    wire signed [32:0] pair1 = product[2] + product[3];
    wire signed [33:0] subtotal = pair0 + pair1;
    wire signed [63:0] sum = accum + subtotal;

    always @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            status <= 0;
            a <= 0; b <= 0; dst <= 0; left <= 0;
            update <= 0; scale <= 0; accum <= 0;
            va <= 0; vb <= 0; result <= 0;
        end else if (issuing && !legal) begin
            status <= 1;
            state <= DONE;
        end else if (rsp_valid && rsp_ready && rsp_error) begin
            status <= 2;
            state <= DONE;
        end else case (state)
            IDLE: if (cmd_valid) begin
                a <= cmd_a; b <= cmd_b; dst <= cmd_dst;
                left <= cmd_beats; update <= cmd_op[0]; scale <= cmd_scale;
                accum <= 0;
                status <= invalid ? 1 : 0;
                state <= invalid ? DONE : READ_A;
            end
            READ_A: if (req_ready) state <= WAIT_A;
            WAIT_A: if (rsp_valid) begin va <= rsp_rdata; state <= READ_B; end
            READ_B: if (req_ready) state <= WAIT_B;
            WAIT_B: if (rsp_valid) begin vb <= rsp_rdata; state <= EXECUTE; end
            EXECUTE: begin
                a <= a + 8; b <= b + 8;
                if (update) begin
                    result <= updated;
                    state <= WRITE;
                end else begin
                    accum <= sum;
                    if (left == 1) begin
                        result <= sum;
                        state <= WRITE;
                    end else begin
                        left <= left - 1'b1;
                        state <= READ_A;
                    end
                end
            end
            WRITE: if (req_ready) state <= WAIT_WR;
            WAIT_WR: if (rsp_valid) begin
                if (left == 1) state <= DONE;
                else begin
                    left <= left - 1'b1;
                    dst <= dst + 8;
                    state <= READ_A;
                end
            end
            DONE: if (done_ready) state <= IDLE;
            default: begin state <= DONE; status <= 2; end
        endcase
    end
endmodule
