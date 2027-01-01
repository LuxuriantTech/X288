// SPDX-License-Identifier: Apache-2.0
// All 8-way score/context dots fit in +/-129032. The reciprocal constants
// below give exact unsigned floors on the corresponding biased interval.
`timescale 1ns/10ps
module m12_quant(
    input wire [31:0] acc,
    input wire score, context_op, by32,
    output wire [15:0] value
);
    // 64 x 127^2 is below 2^20. Avoid a 32-bit variable divider.
    wire [19:0] mag = acc[31] ? -acc[19:0] : acc[19:0];
    wire [16:0] biased = mag[16:0] + (score ? 17'd90 : 17'd63);
    wire [34:0] m181 = biased * 15'd23173;
    wire [34:0] m127 = biased * 18'd132105;
    wire [19:0] q = score ? (m181>>22) : context_op ? (m127>>24) :
                    by32 ? ((mag+20'd16)>>5) : ((mag+20'd8)>>4);
    wire [15:0] sat = (!score && q>127) ? 16'd127 : q[15:0];
    assign value = acc[31] ? -sat : sat;
endmodule
