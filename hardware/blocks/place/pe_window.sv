`timescale 1ns/1ps
`default_nettype none
// One complete PE. Each issue advances two sliding windows by one byte.
// The driver must set first on the first useful issue of each phase and
// must leave at least 16 issues between updates to the same phase.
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
    xpe #(.ISOLATE(2)) dut(
        .clk(clk), .rst(rst), .issue(pending), .first(init_sum), .useful(enabled),
        .phase(dst), .read_phase(src), .a(a), .w(b), .sa(sa), .sw(sb),
        .value(value), .fault(err));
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
endmodule
`default_nettype wire
