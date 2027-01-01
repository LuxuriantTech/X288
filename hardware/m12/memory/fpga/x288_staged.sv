// A shared mapper between the arbiter and the lab RAM. A request occupies
// one slot until the RAM replies. A link reset cancels any in-flight request.
module x288_staged #(
    parameter integer S=3,C=48
) (
    input wire clk,reset,
    input wire [3:0] cmd_valid,
    output wire [3:0] cmd_ready,
    input wire [7:0] cmd_op,
    input wire [163:0] cmd_a,cmd_b,cmd_dst,
    input wire [63:0] cmd_beats,cmd_scale,
    output wire [3:0] done_valid,
    input wire [3:0] done_ready,
    output wire [7:0] status,
    output reg req_valid,
    input wire req_ready,
    output reg req_write,
    output reg [40:0] req_addr,
    output reg [4:0] req_stack,
    output reg [35:0] req_local,
    output reg [63:0] req_wdata,
    output reg [1:0] req_core,
    input wire rsp_valid,
    output wire rsp_ready,
    input wire rsp_error,
    input wire [63:0] rsp_rdata
);
    wire take,write;
    wire [40:0] address;
    wire [63:0] payload;
    wire [1:0] owner;
    // The cluster issues at most one transfer before a response.
    // The unused per-engine stack and offset outputs are pruned.
    x288_cluster #(.S(S), .C(C)) cluster (
        .clk(clk), .reset(reset), .cmd_valid(cmd_valid), .cmd_ready(cmd_ready),
        .cmd_op(cmd_op), .cmd_a(cmd_a), .cmd_b(cmd_b), .cmd_dst(cmd_dst),
        .cmd_beats(cmd_beats), .cmd_scale(cmd_scale),
        .done_valid(done_valid), .done_ready(done_ready), .status(status),
        .req_valid(take), .req_ready(1'b1), .req_write(write), .req_addr(address),
        .req_stack(), .req_local(), .req_wdata(payload), .req_core(owner),
        .rsp_valid(rsp_valid), .rsp_ready(rsp_ready),
        .rsp_error(rsp_error), .rsp_rdata(rsp_rdata)
    );
    reg v,w;
    reg [40:0] a;
    reg [63:0] data;
    reg [1:0] core;
    wire [4:0] stack;
    wire [35:0] offset;
    x288_hbm_map #(.S(S), .C(C)) map(
        .addr(a), .legal(), .quadrant(), .stack(stack), .local_byte(offset)
    );
    always @(posedge clk) begin
        if(reset) begin
            v<=0; req_valid<=0;
        end else begin
            v<=take;
            if(take) begin
                a<=address; data<=payload; core<=owner; w<=write;
            end
            if(v) begin
                req_valid<=1; req_write<=w; req_wdata<=data;
                req_addr<=a; req_core<=core; req_stack<=stack; req_local<=offset;
            end else if(req_ready) req_valid<=0;
        end
    end
endmodule
