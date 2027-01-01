// One group-local, ordered dot product. Exactly one external obligation at a time.
module m12_tile (
    input clk, reset, drain,
    output drained,
    input cmd_valid,
    output cmd_ready,
    input [35:0] cmd_base,
    input [4:0] cmd_beats,
    input cmd_bf16,
    output done_valid,
    input done_ready,
    output reg [1:0] status,
    output reg [4:0] flags,
    output req_valid, req_write,
    output reg req_parity,
    input req_ready,
    output [35:0] req_addr,
    output [63:0] req_wdata,
    input rsp_valid, rsp_error, rsp_parity,
    output rsp_ready,
    input [63:0] rsp_rdata
);
    localparam IDLE=0, CLEAR=1, CLEARED=2, PREP=3, SEND=4, WAIT_MEM=5,
               CHECK=6, ISSUE=7, RESULT=8, DONE=9;
    reg [3:0] state;
    reg [27:0] row;
    reg [4:0] beats, index;
    reg bf16, second, store, addr_parity, bus_fault;
    reg [63:0] pairs;
    reg [31:0] answer;
    assign cmd_ready = !reset && !drain && state==IDLE;
    assign drained = !reset && drain && state==IDLE;
    assign done_valid = !reset && state==DONE;
    assign req_valid = !reset && state==SEND;
    assign req_addr = {row,index,3'b000};
    assign req_write = store;
    assign req_wdata = {{32{answer[31]}},answer};
    assign rsp_ready = !reset && state==WAIT_MEM;

    // Low half first. INT8 memory order is x0,y0,x1,y1 in ascending bytes.
    wire [15:0] x = bf16 ? pairs[15:0] : {pairs[23:16],pairs[7:0]};
    wire [15:0] y = bf16 ? pairs[31:16] : {pairs[31:24],pairs[15:8]};
    wire [1:0] op = state==CLEAR ? 2'd0 : bf16 ? 2'd1 : 2'd2;
    wire [15:0] a = state==CLEAR ? 16'b0 : x;
    wire [15:0] b = state==CLEAR ? 16'b0 : y;
    wire core_ready, core_valid;
    wire [31:0] value;
    wire [4:0] code;
    m12_core unit (
        .clk(clk), .reset(reset),
        .cmd_valid(state==CLEAR || state==ISSUE), .cmd_ready(core_ready),
        .cmd_op(op), .cmd_id(2'b00), .cmd_a(a), .cmd_b(b),
        .cmd_parity(^{op,a,b}), .rsp_valid(core_valid),
        .rsp_ready(state==CLEARED || state==RESULT),
        .rsp_op(), .rsp_id(), .rsp_data(value), .rsp_flags(code)
    );

    always @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            status <= 0;
            flags <= 0;
        end else case (state)
            IDLE: if (cmd_ready && cmd_valid) begin
                flags <= 0;
                status <= 0;
                bf16 <= cmd_bf16;
                row <= cmd_base[35:8];
                index <= 0;
                beats <= cmd_beats;
                answer <= 0;
                store <= 0;
                if ((|cmd_base[7:0]) || !cmd_beats || cmd_base>36'd47999999744) begin
                    status <= 1;
                    state <= DONE;
                end else state <= CLEAR;
            end
            CLEAR: if (core_ready) state <= CLEARED;
            CLEARED: if (core_valid) state <= PREP;
            PREP: begin
                addr_parity <= ^{store,row,index};
                req_parity <= ^{store,row,index,answer};
                state <= SEND;
            end
            SEND: if (req_ready) state <= WAIT_MEM;
            WAIT_MEM: if (rsp_valid) begin
                pairs <= rsp_rdata;
                bus_fault <= rsp_error || (rsp_parity != ^{addr_parity,rsp_error,rsp_rdata});
                state <= CHECK;
            end
            CHECK: begin
                second <= 0;
                if (bus_fault) begin
                    status <= 2;
                    state <= DONE;
                end else if (store) state <= DONE;
                else state <= ISSUE;
            end
            ISSUE: if (core_ready) state <= RESULT;
            RESULT: if (core_valid) begin
                flags <= flags | code;
                if (|code[4:1]) begin
                    status <= 3;
                    state <= DONE;
                end else if (!second) begin
                    second <= 1;
                    pairs <= {32'd0,pairs[63:32]};
                    state <= ISSUE;
                end else begin
                    if (index + 5'd1 == beats) begin
                        answer <= value;
                        index <= 31;
                        store <= 1;
                    end else index <= index + 5'd1;
                    state <= PREP;
                end
            end
            DONE: if (done_ready) state <= IDLE;
            default: state <= IDLE;
        endcase
    end
endmodule
