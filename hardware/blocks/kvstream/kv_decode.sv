`timescale 1ns/1ps
`default_nettype none

// Exact INT6 * positive finite binary16 -> binary32 in two registered stages.
// max(abs(code) * significand) = 32 * 2047 = 65504. No rounding is needed.
module kv_lane (
    input wire clk, advance,
    input wire [5:0] code,
    input wire [15:0] scale,
    output reg [31:0] value
);
    wire [5:0] magnitude = code[5] ? -code : code;
    wire [10:0] mantissa = {|scale[14:10],scale[9:0]};
    wire [4:0] eff = (scale[14:10] == 0) ? 5'd1 : scale[14:10];
    reg [15:0] product;
    reg [7:0] biased;
    reg negative;
    always @(posedge clk) if (advance) begin
        product <= magnitude * mantissa;
        biased <= 8'd117 + eff;
        negative <= code[5];
    end
    wire n8 = !(|product[15:8]);
    wire [15:0] x8 = n8 ? product << 8 : product;
    wire n4 = !(|x8[15:12]);
    wire [15:0] x4 = n4 ? x8 << 4 : x8;
    wire n2 = !(|x4[15:14]);
    wire [15:0] x2 = n2 ? x4 << 2 : x4;
    wire n1 = !x2[15];
    wire [15:0] norm = n1 ? x2 << 1 : x2;
    wire [7:0] fp_exp = biased - {4'b0,n8,n4,n2,n1};
    always @(posedge clk) if (advance)
        value <= (product == 0) ? 32'b0 : {negative, fp_exp, norm[14:0], 8'b0};
endmodule

// One key OR value head. The three scales start at byte offsets 0,38,76.
module kv_decode (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [815:0] in_head,
    input wire in_last, in_error,
    output wire out_valid,
    input wire out_ready,
    output wire [4095:0] out_values,
    output wire out_last, out_error
);
    function automatic bad_scale(input [15:0] s);
        bad_scale = s[15] || s == 0 || (&s[14:10]);
    endfunction
    wire bad = in_error || bad_scale(in_head[15:0]) ||
               bad_scale(in_head[319:304]) || bad_scale(in_head[623:608]);
    reg [1:0] valid, last, error;
    wire advance = !valid[1] || out_ready;
    assign in_ready = !rst && advance;
    assign out_valid = valid[1];
    assign out_last = last[1];
    assign out_error = error[1];
    always @(posedge clk) begin
        if (rst) valid <= 0;
        else if (advance) valid <= {valid[0], in_valid};
        if (advance) begin
            last <= {last[0], in_last};
            error <= {error[0], bad};
        end
    end

    genvar i;
    generate
        for (i = 0; i < 128; i = i+1) begin : channels
            localparam integer OFFSET = (i < 48) ? 0 : (i < 96) ? 304 : 608;
            localparam integer BASE = (i < 48) ? 0 : (i < 96) ? 48 : 96;
            localparam integer POS = OFFSET + 16 + 6*(i-BASE);
            kv_lane lane (.clk(clk), .advance(advance),
                          .code(bad ? 6'b0 : in_head[POS +: 6]),
                          .scale(in_head[OFFSET +: 16]), .value(out_values[32*i +: 32]));
        end
    endgenerate
endmodule

`default_nettype wire
