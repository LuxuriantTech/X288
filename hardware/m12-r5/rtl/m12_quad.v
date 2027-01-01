// M12 R4. Four descriptor slots share a single R3 pipeline and one SRAM port.
module m12_quad (
    input clk, reset,
    input [3:0] cmd_valid,
    output [3:0] cmd_ready,
    input [319:0] cmd_data,
    output [3:0] done_valid,
    input [3:0] done_ready,
    output [15:0] done_code,
    output req_valid, req_write,
    output [11:0] req_addr,
    output [31:0] req_wdata,
    input req_ready, rsp_valid, rsp_error,
    input [31:0] rsp_rdata,
    output rsp_ready
);
    localparam IDLE=4'd0, CHECK=4'd1, SEED=4'd2, LOAD=4'd3,
               GET_A=4'd4, GET_B=4'd5, MAC=4'd6, WAIT_LOAD=4'd7,
               WAIT_MAC=4'd8, GATE=4'd9, STORE=4'd10, DONE=4'd11;
    reg [3:0] state [0:3];
    reg [11:0] a [0:3], b [0:3], d [0:3], g [0:3];
    reg [7:0] count [0:3], step_a [0:3], step_b [0:3], flags [0:3];
    // This register holds the seed, then the operand pair, then the result.
    reg [31:0] data [0:3];
    reg [1:0] code [0:3];

    function [1:0] pick;
        input [3:0] eligible;
        input [1:0] start;
        begin
            if (eligible[start]) pick = start;
            else if (eligible[start+2'd1]) pick = start+2'd1;
            else if (eligible[start+2'd2]) pick = start+2'd2;
            else pick = start+2'd3;
        end
    endfunction

    // Validate both last addresses at full width before any side effect.
    // These two small multipliers are shared by all four descriptor slots.
    wire [3:0] checking, mem_want, core_want;
    reg [1:0] check_rr, mem_rr, core_rr;
    wire [1:0] check_id = pick(checking,check_rr);
    wire [7:0] last = count[check_id] - 8'd1;
    wire [16:0] end_a = last * step_a[check_id] + {5'd0,a[check_id]};
    wire [16:0] end_b = last * step_b[check_id] + {5'd0,b[check_id]};
    wire [7:0] check_flags = flags[check_id];
    wire invalid = (count[check_id] == 0) || (|check_flags[7:5]) ||
                   (check_flags[0] && (|check_flags[4:2])) ||
                   (|end_a[16:12]) || (|end_b[16:12]);

    // Exclude the current owner until the reply transfers. A different
    // slot may use the port on that edge. Freeze the winner on a stall.
    reg mem_busy, mem_hold, core_hold;
    reg [1:0] owner, mem_saved, core_saved;
    wire [1:0] mem_id = mem_hold ? mem_saved : pick(mem_want,mem_rr);
    assign rsp_ready = !reset && mem_busy;
    assign req_valid = !reset && (|mem_want) && (!mem_busy || rsp_valid);
    assign req_write = state[mem_id] == STORE;
    assign req_addr = state[mem_id] == GET_A ? a[mem_id] :
                      state[mem_id] == GET_B ? b[mem_id] :
                      state[mem_id] == GATE ? g[mem_id] : d[mem_id];
    assign req_wdata = req_write ? data[mem_id] : 32'd0;
    wire mem_issue = req_valid && req_ready;
    wire mem_reply = rsp_valid && rsp_ready;

    // Reject unsupported FP32 inputs before rounding, even a subnormal
    // which would have rounded to a valid normal BF16 value.
    wire bad_fp = (&rsp_rdata[30:23]) ||
                  (rsp_rdata[30:23] == 0 && (|rsp_rdata[22:0]));
    wire positive = !rsp_rdata[31] && (|rsp_rdata[30:0]);
    wire increment = rsp_rdata[15] && (rsp_rdata[16] || (|rsp_rdata[14:0]));
    wire [15:0] bf = rsp_rdata[31:16] + {15'd0,increment};
    wire bad_operand = bad_fp || (&bf[14:7]);

    wire [1:0] core_cmd_id = core_hold ? core_saved : pick(core_want,core_rr);
    wire core_cmd_valid = !reset && (|core_want);
    wire core_cmd_ready, core_rsp_valid;
    wire [1:0] core_cmd_op = state[core_cmd_id] == LOAD ? 2'd0 :
                             flags[core_cmd_id][0] ? 2'd2 : 2'd1;
    wire [15:0] core_cmd_a = data[core_cmd_id][31:16];
    wire [15:0] core_cmd_b = data[core_cmd_id][15:0];
    wire core_cmd_parity = ^{core_cmd_op,core_cmd_id,core_cmd_a,core_cmd_b};
    wire [1:0] core_rsp_id, core_rsp_op;
    wire [31:0] core_rsp_data;
    wire [4:0] core_rsp_flags;
    wire core_issue = core_cmd_valid && core_cmd_ready;
    m12_core core (
        .clk(clk), .reset(reset),
        .cmd_valid(core_cmd_valid), .cmd_ready(core_cmd_ready),
        .cmd_id(core_cmd_id), .cmd_op(core_cmd_op),
        .cmd_a(core_cmd_a), .cmd_b(core_cmd_b), .cmd_parity(core_cmd_parity),
        .rsp_valid(core_rsp_valid), .rsp_ready(1'b1),
        .rsp_id(core_rsp_id), .rsp_op(core_rsp_op),
        .rsp_data(core_rsp_data), .rsp_flags(core_rsp_flags)
    );

    always @(posedge clk) begin
        if (reset) begin
            check_rr <= 0;
            mem_rr <= 0;
            core_rr <= 0;
            mem_busy <= 0;
            mem_hold <= 0;
            core_hold <= 0;
        end else begin
            if (|checking) check_rr <= check_id + 2'd1;
            mem_busy <= mem_issue || (mem_busy && !mem_reply);
            mem_hold <= req_valid && !req_ready;
            core_hold <= core_cmd_valid && !core_cmd_ready;
            if (req_valid) mem_saved <= mem_id;
            if (core_cmd_valid) core_saved <= core_cmd_id;
            if (mem_issue) begin
                owner <= mem_id;
                mem_rr <= mem_id + 2'd1;
            end
            if (core_issue) core_rr <= core_cmd_id + 2'd1;
        end
    end

    genvar i;
    generate for (i=0;i<4;i=i+1) begin: slot
        assign cmd_ready[i] = !reset && state[i] == IDLE;
        assign done_valid[i] = !reset && state[i] == DONE;
        assign done_code[4*i+:4] = {2'd0,code[i]};
        assign checking[i] = state[i] == CHECK;
        assign core_want[i] = state[i] == LOAD || state[i] == MAC;
        assign mem_want[i] = !(mem_busy && owner == i) &&
            (state[i] == SEED || state[i] == GET_A || state[i] == GET_B ||
             state[i] == GATE || state[i] == STORE);
        wire dot = flags[i][0];
        wire operand = state[i] == GET_A || state[i] == GET_B;
        wire clamp = flags[i][3] && (core_rsp_data[31] || !(|core_rsp_data[30:0]));

        always @(posedge clk) begin
            if (reset) begin
                state[i] <= IDLE;
                code[i] <= 0;
            end else if (cmd_valid[i] && cmd_ready[i]) begin
                {flags[i],step_b[i],step_a[i],count[i],g[i],d[i],b[i],a[i]}
                    <= cmd_data[80*i+:80];
                data[i] <= 0;
                code[i] <= 0;
                state[i] <= CHECK;
            end else if (checking[i] && check_id == i) begin
                if (invalid) begin
                    state[i] <= DONE;
                    code[i] <= 1;
                end else state[i] <= flags[i][1] ? SEED : LOAD;
            end else if (mem_reply && owner == i) begin
                if (rsp_error) begin
                    state[i] <= DONE;
                    code[i] <= 3;
                end else if (!dot && state[i] != STORE &&
                             (operand ? bad_operand : bad_fp)) begin
                    state[i] <= DONE;
                    code[i] <= 2;
                end else case (state[i])
                    SEED: begin
                        data[i] <= rsp_rdata;
                        state[i] <= LOAD;
                    end
                    GET_A: begin
                        data[i][31:16] <= dot ? rsp_rdata[15:0] :
                                         {bf[15] ^ flags[i][2],bf[14:0]};
                        state[i] <= GET_B;
                    end
                    GET_B: begin
                        data[i][15:0] <= dot ? rsp_rdata[15:0] : bf;
                        state[i] <= MAC;
                    end
                    GATE: begin
                        if (!positive) data[i] <= 0;
                        state[i] <= STORE;
                    end
                    STORE: state[i] <= DONE;
                    default: state[i] <= IDLE;
                endcase
            end else if (core_issue && core_cmd_id == i) begin
                state[i] <= state[i] == LOAD ? WAIT_LOAD : WAIT_MAC;
            end else if (core_rsp_valid && core_rsp_id == i) begin
                if (|core_rsp_flags[4:1]) begin
                    code[i] <= 2;
                    state[i] <= DONE;
                end else if (state[i] == WAIT_LOAD) begin
                    state[i] <= GET_A;
                end else if (count[i] != 1) begin
                    a[i] <= a[i] + {4'd0,step_a[i]};
                    b[i] <= b[i] + {4'd0,step_b[i]};
                    count[i] <= count[i] - 8'd1;
                    state[i] <= GET_A;
                end else begin
                    data[i] <= clamp ? 0 : core_rsp_data;
                    state[i] <= flags[i][4] ? GATE : STORE;
                end
            end else if (done_valid[i] && done_ready[i]) state[i] <= IDLE;
        end
    end endgenerate
endmodule
