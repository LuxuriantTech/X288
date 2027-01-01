// Four independent descriptor channels, one shared request/response transport.
// Channel i occupies bits [i*WIDTH +: WIDTH]. Reset also cancels the link peer.
module x288_cluster #(
    parameter integer S = 3,
    parameter integer C = 48
) (
    input  wire clk, reset,
    input  wire [3:0] cmd_valid,
    output wire [3:0] cmd_ready,
    input  wire [7:0] cmd_op,
    input  wire [163:0] cmd_a, cmd_b, cmd_dst,
    input  wire [63:0] cmd_beats, cmd_scale,
    output wire [3:0] done_valid,
    input  wire [3:0] done_ready,
    output wire [7:0] status,

    output wire req_valid,
    input  wire req_ready,
    output wire req_write,
    output wire [40:0] req_addr,
    output wire [4:0] req_stack,
    output wire [35:0] req_local,
    output wire [63:0] req_wdata,
    output wire [1:0] req_core,
    input  wire rsp_valid,
    output wire rsp_ready,
    input  wire rsp_error,
    input  wire [63:0] rsp_rdata
);
    wire [3:0] ask, accept, writing, returning, listening;
    wire [40:0] address [0:3];
    wire [4:0] stack_id [0:3];
    wire [35:0] offset [0:3];
    wire [63:0] payload [0:3];
    reg [1:0] head, owner, held;
    reg pending, locked;

    genvar i;
    generate for (i=0; i<4; i=i+1) begin: cores
        x288_vector #(.S(S), .C(C)) engine (
            .clk(clk), .reset(reset),
            .cmd_valid(cmd_valid[i]), .cmd_ready(cmd_ready[i]),
            .cmd_op(cmd_op[i*2 +: 2]), .cmd_a(cmd_a[i*41 +: 41]),
            .cmd_b(cmd_b[i*41 +: 41]), .cmd_dst(cmd_dst[i*41 +: 41]),
            .cmd_beats(cmd_beats[i*16 +: 16]), .cmd_scale(cmd_scale[i*16 +: 16]),
            .done_valid(done_valid[i]), .done_ready(done_ready[i]),
            .status(status[i*2 +: 2]),
            .req_valid(ask[i]), .req_ready(accept[i]), .req_write(writing[i]),
            .req_addr(address[i]), .req_stack(stack_id[i]), .req_local(offset[i]),
            .req_wdata(payload[i]), .rsp_valid(returning[i]), .rsp_ready(listening[i]),
            .rsp_error(rsp_error), .rsp_rdata(rsp_rdata)
        );
        assign accept[i] = req_valid && req_ready && req_core == i;
        assign returning[i] = !reset && pending && rsp_valid && owner == i;
    end endgenerate

    // Descend so the smallest cyclic distance wins. The two-bit index wraps.
    integer distance;
    reg [1:0] pick;
    always @* begin
        pick = head;
        for (distance=3; distance>=0; distance=distance-1)
            if (ask[(head + distance) & 3]) pick = head + distance[1:0];
    end
    assign req_core  = locked ? held : pick;
    assign req_valid = !reset && !pending && ask[req_core];
    assign req_write = writing[req_core];
    assign req_addr  = address[req_core];
    assign req_stack = stack_id[req_core];
    assign req_local = offset[req_core];
    assign req_wdata = payload[req_core];
    assign rsp_ready = !reset && pending && listening[owner];

    always @(posedge clk) begin
        if (reset) begin
            head <= 0;
            owner <= 0;
            pending <= 0;
            locked <= 0;
            held <= 0;
        end else if (pending) begin
            if (rsp_valid && rsp_ready) pending <= 0;
        end else if (req_valid) begin
            if (req_ready) begin
                owner <= req_core;
                head <= req_core + 2'd1;
                pending <= 1;
                locked <= 0;
            end else begin
                held <= req_core;
                locked <= 1;
            end
        end
    end
endmodule
