// SPDX-License-Identifier: Apache-2.0
// M12 R6. One registered transaction at a time, independent R5 execution.
// See README.md for the request encoding and ordering rules.
module m12_fabric #(parameter ISLANDS = 2) (
    input clk, reset,
    input req_valid,
    output req_ready,
    input [2:0] req_op,
    input [31:0] req_mask,
    input [4:0] req_source,
    input [11:0] req_addr, req_dest,
    input [79:0] req_payload,
    input req_last,
    output rsp_valid,
    input rsp_ready,
    output reg [1:0] rsp_code,
    output reg [31:0] rsp_data
);
    localparam WRITE=0, READ=1, COPY=2, SUM=3, PUSH0=4, PUSH1=5, FENCE=6;
    localparam IDLE=0, DRAIN=1, ADMIT=2, FETCH=3, STORE=4, RESP=5;
    localparam [31:0] PRESENT = 32'hffffffff >> (32-ISLANDS);
    generate if (ISLANDS < 1 || ISLANDS > 32) begin: invalid_parameter
        initial $fatal(1, "ISLANDS must be 1..32");
    end endgenerate

    reg [2:0] state, op;
    reg [ISLANDS-1:0] targets, involved, pending, waiting;
    reg [11:0] addr, dest;
    reg [79:0] payload;
    reg last;
    wire [31:0] source = 32'd1 << req_source;
    wire invalid = (req_mask == 0) || |(req_mask & ~PRESENT) || req_op == 7 ||
                   (req_op == COPY && req_source >= ISLANDS) ||
                   (req_op == READ && |(req_mask & (req_mask-1'b1)));
    assign req_ready = !reset && state == IDLE;
    assign rsp_valid = !reset && state == RESP;

    wire [ISLANDS-1:0] quiet, failed, admitted, sent, returned, bad;
    wire [31:0] words [0:ISLANDS-1];
    wire memory = !reset && (state == FETCH || state == STORE);
    wire store = state == STORE;
    wire [11:0] location = store && op == COPY ? dest : addr;
    genvar i;
    generate for (i=0;i<ISLANDS;i=i+1) begin: island
        wire [1:0] ready, idle, failed_local;
        wire push = !reset && state == ADMIT && pending[i];
        wire [1:0] valid = op == PUSH1 ? {push,1'b0} : {1'b0,push};
        wire mem_valid = memory && pending[i];
        wire mem_ready, result_valid, result_error;
        wire result_ready = memory && waiting[i];
        assign quiet[i] = &idle;
        assign failed[i] = |failed_local;
        assign admitted[i] = |(valid & ready);
        assign sent[i] = mem_valid && mem_ready;
        assign returned[i] = result_valid && result_ready;
        assign bad[i] = returned[i] && result_error;
        m12_dispatch #(.CORES(8), .XOR_BANK(0)) tile (
            .clk(clk), .reset(reset),
            .in_valid(valid), .in_ready(ready), .in_data({2{payload}}),
            .in_last({2{last}}), .idle(idle), .failed(failed_local),
            .host_req_valid(mem_valid), .host_req_write(store),
            .host_req_addr(location), .host_req_wdata(payload[31:0]),
            .host_req_ready(mem_ready), .host_rsp_valid(result_valid),
            .host_rsp_error(result_error), .host_rsp_rdata(words[i]),
            .host_rsp_ready(result_ready)
        );
    end endgenerate

    // A masked binary reduction. An ordinary read or copy contributes one
    // word. Truncation at every node implements modular addition.
    wire [31:0] tree [1:63];
    generate for (i=0;i<32;i=i+1) begin: leaf
        if (i<ISLANDS) assign tree[32+i] = returned[i] ? words[i] : 32'd0;
        else assign tree[32+i] = 32'd0;
    end
    for (i=1;i<32;i=i+1) begin: branch
        assign tree[i] = tree[2*i] + tree[2*i+1];
    end endgenerate
    wire [ISLANDS-1:0] requests_left = pending & ~sent;
    wire [ISLANDS-1:0] replies_left = (waiting & ~returned) | sent;
    wire [31:0] total = rsp_data + tree[1];

    always @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            pending <= 0;
            waiting <= 0;
            rsp_code <= 0;
            rsp_data <= 0;
        end else case (state)
            IDLE: if (req_valid) begin
                op <= req_op;
                addr <= req_addr;
                dest <= req_dest;
                payload <= req_payload;
                last <= req_last;
                targets <= req_mask[ISLANDS-1:0];
                involved <= req_mask[ISLANDS-1:0] |
                            (req_op == COPY ? source[ISLANDS-1:0] : {ISLANDS{1'b0}});
                pending <= req_op == COPY ? source[ISLANDS-1:0] : req_mask[ISLANDS-1:0];
                waiting <= 0;
                rsp_code <= invalid ? 1 : 0;
                rsp_data <= 0;
                state <= invalid ? RESP :
                         req_op == PUSH0 || req_op == PUSH1 ? ADMIT : DRAIN;
            end
            ADMIT: begin
                pending <= pending & ~admitted;
                if (!(|(pending & ~admitted))) state <= RESP;
            end
            DRAIN: if (!(|(~quiet & involved))) begin
                if (op == FENCE) begin
                    rsp_data <= failed & targets;
                    rsp_code <= |(failed & targets) ? 3 : 0;
                    state <= RESP;
                end else state <= op == WRITE ? STORE : FETCH;
            end
            FETCH, STORE: begin
                pending <= requests_left;
                waiting <= replies_left;
                if (|bad) rsp_code <= 2;
                if (state == FETCH) rsp_data <= total;
                if (!(|requests_left) && !(|replies_left)) begin
                    if (|bad || rsp_code != 0) begin
                        state <= RESP;
                        rsp_data <= 0;
                    end else if (state == FETCH && op == COPY) begin
                        payload[31:0] <= total;
                        pending <= targets;
                        rsp_data <= 0;
                        state <= STORE;
                    end else state <= RESP;
                end
            end
            RESP: if (rsp_ready) state <= IDLE;
            default: state <= IDLE;
        endcase
    end
endmodule
