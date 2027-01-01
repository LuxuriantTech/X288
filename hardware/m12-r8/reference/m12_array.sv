// One lockstep vector at a time. Every island contains eight actual R5 cores.
module m12_array (
    input wire clk, reset,
    input wire in_valid,
    output wire in_ready,
    input wire in_first, in_last,
    input wire [4095:0] in_a, in_b,
    output wire out_valid,
    input wire out_ready,
    output wire [8191:0] out_data,
    output wire out_fault
);
    localparam [1:0] LOAD = 2'd0, DOT2 = 2'd2;
    localparam [1:0] IDLE = 0, FIRST = 1, BODY = 2, DRAIN = 3;
    reg [1:0] state;
    reg [2:0] pending;
    reg [5:0] terms;
    reg fault, expect_load;
    wire [255:0] core_ready, core_valid, core_fault;
    wire [255:0] dot_fire;
    wire loading = state == IDLE;
    wire [1:0] op = loading ? LOAD : DOT2;
    wire [1:0] expected_op = expect_load ? LOAD : DOT2;

    // R5 ready is independent of valid. Issue only on unanimous readiness.
    // The producer holds the first beat while the implicit zero LOAD executes.
    wire can_issue = !reset && (&core_ready);
    assign in_ready = can_issue && (state == FIRST || state == BODY);
    wire issue = in_valid && (loading ? can_issue : in_ready);
    wire final_head = state == DRAIN && pending == 1;
    wire all_valid = !reset && (&core_valid);
    wire pop = all_valid && (!final_head || out_ready);
    assign out_valid = all_valid && final_head;
    assign out_fault = out_valid && (fault || (|core_fault));

    genvar i, j;
    generate
        for (i = 0; i < 32; i = i+1) begin : island
            for (j = 0; j < 8; j = j+1) begin : lane
                localparam integer L = 8*i+j;
                wire [15:0] a = loading ? 16'd0 : in_a[16*L +: 16];
                wire [15:0] b = loading ? 16'd0 : in_b[16*L +: 16];
                wire [1:0] rsp_op, rsp_id;
                wire [4:0] flags;
                m12_core core (
                    .clk(clk), .reset(reset),
                    .cmd_valid(issue), .cmd_ready(core_ready[L]),
                    .cmd_op(op), .cmd_id(2'd0), .cmd_a(a), .cmd_b(b),
                    .cmd_parity(^{op,2'd0,a,b}),
                    .rsp_valid(core_valid[L]), .rsp_ready(pop),
                    .rsp_op(rsp_op), .rsp_id(rsp_id),
                    .rsp_data(out_data[32*L +: 32]), .rsp_flags(flags)
                );
                assign dot_fire[L] = issue && core_ready[L] && op == DOT2;
                assign core_fault[L] = (|flags) || rsp_id != 0 || rsp_op != expected_op;
            end
        end
    endgenerate

    // Count commands, including LOAD, until all 256 reply FIFOs pop together.
    // The final reply stays in those FIFOs for the full duration of a stall.
    always @(posedge clk) begin
        if (reset) begin
            state <= IDLE;
            pending <= 0;
            terms <= 0;
            fault <= 0;
            expect_load <= 0;
        end else begin
            if (issue != pop)
                pending <= issue ? pending + 3'd1 : pending - 3'd1;
            if (issue && loading) begin
                state <= FIRST;
                expect_load <= 1;
                fault <= 0;
                terms <= 0;
            end
            if (in_valid && in_ready) begin
                if (in_first != (state == FIRST) || terms >= 32)
                    fault <= 1;
                if (terms < 32) terms <= terms + 6'd1;
                state <= in_last ? DRAIN : BODY;
            end
            if (pop) begin
                expect_load <= 0;
                if (|core_fault) fault <= 1;
                if (final_head) state <= IDLE;
            end
        end
    end
endmodule
