`timescale 1ns/1ps
`default_nettype none
// Experimental ECP5 wrapper. Isolation matches ISOLATE=2 but is moved to
// a register boundary before the unmodified PE with its input mux disabled.
module window(
    input wire clk, rst,
    input wire issue, first, useful,
    input wire [3:0] phase, read_phase,
    input wire [7:0] a_byte, b_byte, scale_a, scale_b,
    output reg [31:0] result,
    output reg fault
);
    reg [63:0] a, b;
    reg [7:0] sa, sb;
    reg pending, init_sum, enabled;
    reg [3:0] dst, src;
    wire [31:0] value;
    wire err;
    // Same sliding window and output registers as in pe_window.sv.
    always @(posedge clk) begin
        if (rst) begin
            a <= 0;
            b <= 0;
            pending <= 0;
            fault <= 0;
        end else begin
            pending <= issue;
            if (issue) begin
                a <= {a[55:0], a_byte};
                b <= {b[55:0], b_byte};
                sa <= scale_a;
                sb <= scale_b;
                init_sum <= first;
                enabled <= useful;
                dst <= phase;
            end
            src <= read_phase;
            result <= value;
            fault <= err;
        end
    end
    // Delay the data and all transaction tags by exactly one clock.
    // The diagnostic read port is independent of the issue stream.
    reg [63:0] qa, qb;
    reg [7:0] qsa, qsb;
    reg qissue, qfirst, quseful;
    reg [3:0] qphase;
    always @(posedge clk) begin
        qissue <= !rst && pending;
        qfirst <= init_sum;
        quseful <= enabled;
        qphase <= dst;
        qa <= enabled ? a : 64'b0;
        qb <= enabled ? b : 64'b0;
        qsa <= enabled ? sa : 8'b0;
        qsb <= enabled ? sb : 8'b0;
    end
    xpe #(.ISOLATE(0)) dut(
        .clk(clk), .rst(rst), .issue(qissue), .first(qfirst), .useful(quseful),
        .phase(qphase), .read_phase(src), .a(qa), .w(qb), .sa(qsa), .sw(qsb),
        .value(value), .fault(err));
endmodule
`default_nettype wire
