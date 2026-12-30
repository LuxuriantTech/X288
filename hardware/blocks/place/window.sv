`timescale 1ns/1ps
`default_nettype none
// Each accepted pair slides the two 16-value windows by two E2M1 codes.
// The first seven windows have leading zeros. Each accepted pair generates
// one output, including during priming. Two elastic registers bound the DUT.
module window(
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [7:0] a_byte, b_byte,
`ifdef LANE
    input wire [7:0] scale_a, scale_b,
    output reg invalid,
    output reg [31:0] result,
`else
    output reg [15:0] result,
`endif
    output reg out_valid,
    input wire out_ready
);
    reg [63:0] a, b;
    reg pending;
    wire accept, produced;
    wire take = !out_valid || out_ready;
    assign in_ready = !rst && (!pending || accept);
`ifdef LANE
    reg [7:0] sa, sb;
    wire err;
    wire [31:0] value;
    fp4_lane dut(.scale_a(sa), .scale_b(sb), .fp32_bits(value), .invalid(err),
`else
    wire signed [15:0] value;
`ifdef SHORT
    fp4_dot16_short dut(.dot_q4(value),
`else
    fp4_dot16 dut(.dot_q4(value),
`endif
`endif
        .clk(clk), .rst(rst), .in_valid(pending), .in_ready(accept),
        .a(a), .b(b), .out_valid(produced), .out_ready(take));

    always @(posedge clk) begin
        if (rst) begin
            a <= 0;
            b <= 0;
            pending <= 0;
            out_valid <= 0;
        end else begin
            if (in_ready) begin
                pending <= in_valid;
                if (in_valid) begin
                    a <= {a[55:0], a_byte};
                    b <= {b[55:0], b_byte};
`ifdef LANE
                    sa <= scale_a;
                    sb <= scale_b;
`endif
                end
            end
            if (take) begin
                out_valid <= produced;
                result <= value;
`ifdef LANE
                invalid <= err;
`endif
            end
        end
    end
endmodule
`default_nettype wire
