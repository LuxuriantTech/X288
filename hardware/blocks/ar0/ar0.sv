`timescale 1ns/1ps
`default_nettype none

// One sequencer, four independent register banks and ALUs, one data port.
// The host owns the two local memories only while the core is idle.
module ar0 #(
    parameter integer BROADCAST = 0
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        start,
    input  wire        host_we,
    input  wire        host_imem,
    input  wire [7:0]  host_addr,
    input  wire [31:0] host_wdata,
    output wire [31:0] host_rdata,
    output wire        busy,
    output reg         fault,
    output reg  [7:0]  pc,
    output reg  [3:0]  mask
);
    localparam [7:0] NOP=8'h00, LI=8'h01, LANE=8'h02, ADD=8'h03,
                     ADDI=8'h04, MUL=8'h05, LOAD=8'h06, STORE=8'h07,
                     DOT4=8'h08, LT=8'h09, ALL=8'h0a, ANY=8'h0b,
                     JMP=8'h0c, BAND=8'h0d, SHR=8'h0e, SUB=8'h0f, HALT=8'hff;
    localparam [1:0] IDLE=0, EXEC=1, MEM=2;
    reg [1:0] state;
    reg [1:0] slot;
    reg broadcast_load;
    assign busy = state != IDLE;
    wire launch = !busy && start;
    wire host_write = !rst && !busy && !start && host_we;

    reg [31:0] imem [0:255];
    reg [31:0] dmem [0:255];
    wire [31:0] insn = imem[busy ? pc : host_addr];
    wire [7:0] op = insn[31:24];
    wire [3:0] rd = insn[23:20];
    wire [3:0] ra = insn[19:16];
    wire [3:0] rb = insn[15:12];
    wire [31:0] imm = {{20{insn[11]}}, insn[11:0]};
    wire [7:0] address [0:3];
    wire [31:0] data_b [0:3];
    wire [3:0] less;

    // Choose an active reference, even if lane zero is disabled. Compare
    // physical word addresses, after wraparound. Empty masks keep four slots.
    wire [1:0] first = mask[0] ? 2'd0 : mask[1] ? 2'd1 : mask[2] ? 2'd2 : 2'd3;
    wire [7:0] ref_addr = address[first];
    wire [3:0] same_addr;
    wire share = BROADCAST != 0 && op == LOAD && (|mask) && (&(same_addr | ~mask));

    // Both instruction and mask stay fixed through all four memory slots.
    // Increasing slot order resolves conflicting stores in favor of the last.
    wire [7:0] data_addr = busy ? address[slot] : host_addr;
    wire [31:0] data_read = dmem[data_addr];
    wire [31:0] data_write = busy ? data_b[slot] : host_wdata;
    wire store_en = !rst && state == MEM && op == STORE && mask[slot];
    assign host_rdata = busy ? 32'b0 : (host_imem ? insn : data_read);
    always @(posedge clk) begin
        if (host_write && host_imem)
            imem[host_addr] <= host_wdata;
        if (store_en || (host_write && !host_imem))
            dmem[data_addr] <= data_write;
    end

    always @(posedge clk) begin
        if (rst || launch) begin
            state <= rst ? IDLE : EXEC;
            pc <= 0;
            mask <= 4'hf;
            fault <= 0;
            slot <= 0;
            broadcast_load <= 0;
        end else if (state == EXEC) begin
            case (op)
                NOP, LI, LANE, ADD, ADDI, MUL, DOT4, BAND, SHR, SUB:
                    pc <= pc + 8'd1;
                LOAD, STORE: begin
                    slot <= share ? first : 0;
                    broadcast_load <= share;
                    state <= MEM;
                end
                LT: begin
                    mask <= less;
                    pc <= pc + 8'd1;
                end
                ALL: begin
                    mask <= 4'hf;
                    pc <= pc + 8'd1;
                end
                ANY: pc <= (|mask) ? imm[7:0] : pc + 8'd1;
                JMP: pc <= imm[7:0];
                HALT: state <= IDLE;
                default: begin
                    fault <= 1;
                    state <= IDLE;
                end
            endcase
        end else if (state == MEM) begin
            if (broadcast_load || slot == 2'd3) begin
                state <= EXEC;
                pc <= pc + 8'd1;
            end else slot <= slot + 2'd1;
        end
    end

    genvar lane, j;
    generate
        for (lane = 0; lane < 4; lane = lane+1) begin : simd
            // R0 has no physical storage. Reading an old rd is required by DOT4.
            reg [31:0] bank [1:15];
            wire [31:0] a = (ra == 0) ? 0 : bank[ra];
            wire [31:0] b = (rb == 0) ? 0 : bank[rb];
            wire [31:0] d = (rd == 0) ? 0 : bank[rd];
            assign less[lane] = $signed(a) < $signed(b);
            assign address[lane] = a[7:0] + imm[7:0];
            assign same_addr[lane] = address[lane] == ref_addr;
            assign data_b[lane] = b;

            wire signed [31:0] product [0:3];
            for (j = 0; j < 4; j = j+1) begin : packed_mul
                wire signed [3:0] weight = a[4*j +: 4];
                wire signed [7:0] activation = b[8*j +: 8];
                wire signed [11:0] p = weight * activation;
                assign product[j] = {{20{p[11]}}, p};
            end
            wire [31:0] sum = (product[0] + product[1]) + (product[2] + product[3]);
            reg [31:0] result;
            reg write_alu;
            always @* begin
                write_alu = 1;
                case (op)
                    LI:   result = imm;
                    LANE: result = lane;
                    ADD:  result = a + b;
                    ADDI: result = a + imm;
                    MUL:  result = a * b;
                    DOT4: result = d + sum;
                    BAND: result = a & b;
                    SHR:  result = a >> imm[4:0];
                    SUB:  result = a - b;
                    default: begin
                        result = 0;
                        write_alu = 0;
                    end
                endcase
            end
            wire load_lane = state == MEM && op == LOAD && (broadcast_load || slot == lane);
            wire alu_lane = state == EXEC && write_alu;
            integer r;
            always @(posedge clk) begin
                if (rst || launch) begin
                    for (r = 1; r <= 15; r = r+1)
                        bank[r] <= 0;
                end else if (mask[lane] && rd != 0 && (load_lane || alu_lane))
                    bank[rd] <= load_lane ? data_read : result;
            end
        end
    endgenerate
endmodule

`default_nettype wire
