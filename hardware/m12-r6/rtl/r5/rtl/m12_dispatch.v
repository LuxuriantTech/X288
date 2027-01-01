// Two buffered command streams share one cluster with four contexts per core.
// CORES = 8 for R5, 4 for the paired control.
module m12_dispatch #(parameter CORES = 8, parameter XOR_BANK = 0) (
    input clk, reset,
    input [1:0] in_valid,
    output [1:0] in_ready,
    input [159:0] in_data,
    input [1:0] in_last,
    output [1:0] idle,
    output reg [1:0] failed,
    input host_req_valid, host_req_write,
    input [11:0] host_req_addr,
    input [31:0] host_req_wdata,
    output host_req_ready, host_rsp_valid, host_rsp_error,
    output [31:0] host_rsp_rdata,
    input host_rsp_ready
);
    localparam LANES = 4*CORES;
    localparam CW = $clog2(CORES);
    wire [LANES-1:0] cmd_valid, cmd_ready, done_valid;
    wire [80*LANES-1:0] cmd_data;
    wire [4*LANES-1:0] done_code;
    reg [159:0] payload;
    reg [1:0] queued, barrier;
    reg [CW-1:0] train_rr, infer_rr;
    reg [LANES-1:0] training, inference;
    reg infer_turn;

    // First eligible lane at or after the core pointer, wrapping once.
    function [LANES-1:0] select_lane;
        input [LANES-1:0] eligible;
        input [CW-1:0] start;
        reg [LANES-1:0] suffix, pool;
        integer c;
        begin
            for (c=0; c<CORES; c=c+1)
                suffix[c*4+:4] = (c >= start) ? eligible[c*4+:4] : 4'd0;
            pool = |suffix ? suffix : eligible;
            select_lane = pool & (~pool + 1'b1);
        end
    endfunction

    // Exactly one grant bit when this value is sampled.
    function [CW-1:0] next_core;
        input [LANES-1:0] grant;
        integer c;
        begin
            next_core = 0;
            for (c=0; c<CORES-1; c=c+1)
                if (|grant[c*4+:4]) next_core = c+1;
        end
    endfunction

    // The cluster advertises empty slots from registered state. Never issue
    // to an occupied slot. Each stream can borrow all other idle contexts.
    wire [LANES-1:0] train_home = cmd_ready & {CORES{4'h7}};
    wire [LANES-1:0] infer_home = cmd_ready & {CORES{4'h8}};
    wire [LANES-1:0] train_first = select_lane(|train_home ? train_home : cmd_ready, train_rr);
    wire [LANES-1:0] infer_first = select_lane(|infer_home ? infer_home : cmd_ready, infer_rr);
    wire collide = (&queued) && (|(train_first & infer_first));
    // A collision implies that only one class of context is available.
    // Retry the loser on a different lane, or rotate priority if none exists.
    wire [LANES-1:0] retry_lane = select_lane(cmd_ready & ~train_first,
                                        infer_turn ? train_rr : infer_rr);
    wire [LANES-1:0] train_grant = !queued[0] ? {LANES{1'b0}} :
                              collide && infer_turn ? retry_lane : train_first;
    wire [LANES-1:0] infer_grant = !queued[1] ? {LANES{1'b0}} :
                              collide && !infer_turn ? retry_lane : infer_first;
    assign cmd_valid = train_grant | infer_grant;
    wire [1:0] issue = {|infer_grant, |train_grant};
    wire [LANES-1:0] bad;
    genvar i;
    generate for (i=0;i<LANES;i=i+1) begin: lanes
        assign cmd_data[i*80+:80] = infer_grant[i] ? payload[159:80] : payload[79:0];
        assign bad[i] = done_valid[i] && (|done_code[i*4+:4]);
    end endgenerate

    // Buffered descriptors count as outstanding from their input transfer.
    // Retire all simultaneous completions, including those from borrowed slots.
    wire [LANES-1:0] train_next = (training & ~done_valid) | train_grant;
    wire [LANES-1:0] infer_next = (inference & ~done_valid) | infer_grant;
    assign idle = ~(queued | {|inference, |training});
    assign in_ready = {2{!reset}} & ~barrier & (~queued | issue);
    wire [1:0] take = in_ready & in_valid;
    wire [1:0] queued_next = (queued & ~issue) | take;
    wire [1:0] active_next = queued_next | {|infer_next, |train_next};

    always @(posedge clk) begin
        if (reset) begin
            queued <= 0;
            barrier <= 0;
            training <= 0;
            inference <= 0;
            train_rr <= 0;
            infer_rr <= 0;
            infer_turn <= 0;
            failed <= 0;
        end else begin
            if (take[0]) payload[79:0] <= in_data[79:0];
            if (take[1]) payload[159:80] <= in_data[159:80];
            queued <= queued_next;
            training <= train_next;
            inference <= infer_next;
            barrier <= (barrier & active_next) | (take & in_last);
            failed <= failed | {|(bad & inference), |(bad & training)};
            if (issue[0]) train_rr <= next_core(train_grant);
            if (issue[1]) infer_rr <= next_core(infer_grant);
            if (collide && !(|retry_lane)) infer_turn <= !infer_turn;
        end
    end

    m12_cluster #(.CORES(CORES), .XOR_BANK(XOR_BANK)) cluster (
        .clk(clk), .reset(reset),
        .cmd_valid(cmd_valid), .cmd_ready(cmd_ready), .cmd_data(cmd_data),
        .done_valid(done_valid), .done_ready({LANES{1'b1}}), .done_code(done_code),
        .host_req_valid(host_req_valid), .host_req_write(host_req_write),
        .host_req_addr(host_req_addr), .host_req_wdata(host_req_wdata),
        .host_req_ready(host_req_ready), .host_rsp_valid(host_rsp_valid),
        .host_rsp_error(host_rsp_error), .host_rsp_rdata(host_rsp_rdata),
        .host_rsp_ready(host_rsp_ready));
endmodule
