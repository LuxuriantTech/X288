`timescale 1ns/1ps
`default_nettype none

// Two packed E2M1 vectors, least significant nibble first. The signed
// output is four times their dot product, before both block scales.
module fp4_dot16 (
    input  wire               clk,
    input  wire               rst,
    input  wire               in_valid,
    output wire               in_ready,
    input  wire [63:0]        a,
    input  wire [63:0]        b,
    output wire               out_valid,
    input  wire               out_ready,
    output wire signed [15:0] dot_q4
);
    // Twice the unsigned magnitude. Both encodings of zero yield zero.
    function automatic [3:0] mag2(input [2:0] code);
        begin
            case (code)
                3'd0: mag2 = 4'd0;
                3'd1: mag2 = 4'd1;
                3'd2: mag2 = 4'd2;
                3'd3: mag2 = 4'd3;
                3'd4: mag2 = 4'd4;
                3'd5: mag2 = 4'd6;
                3'd6: mag2 = 4'd8;
                3'd7: mag2 = 4'd12;
            endcase
        end
    endfunction

    reg [4:0] valid;
    wire advance = !valid[4] || out_ready;
    assign in_ready = !rst && advance;
    assign out_valid = valid[4];
    always @(posedge clk) begin
        if (rst) valid <= 0;
        else if (advance) valid <= {valid[3:0], in_valid};
    end

    // Only the valid bits require reset. Invalid payloads are unspecified.
    // The global enable holds all stages, including bubbles, on a stall.
    reg signed  [8:0] products [0:15];
    reg signed  [9:0] sum2 [0:7];
    reg signed [10:0] sum4 [0:3];
    reg signed [11:0] sum8 [0:1];
    reg signed [12:0] sum16;
    genvar i;
    generate
        for (i = 0; i < 16; i = i+1) begin : mul
            wire [3:0] am = mag2(a[4*i +: 3]);
            wire [3:0] bm = mag2(b[4*i +: 3]);
            wire [7:0] magnitude = am * bm;
            wire negative = a[4*i+3] ^ b[4*i+3];
            wire signed [8:0] p = $signed({1'b0, magnitude});
            always @(posedge clk)
                if (advance) products[i] <= negative ? -p : p;
        end
        for (i = 0; i < 8; i = i+1) begin : pairs
            always @(posedge clk)
                if (advance) sum2[i] <= products[2*i] + products[2*i+1];
        end
        for (i = 0; i < 4; i = i+1) begin : groups4
            always @(posedge clk)
                if (advance) sum4[i] <= sum2[2*i] + sum2[2*i+1];
        end
        for (i = 0; i < 2; i = i+1) begin : groups8
            always @(posedge clk)
                if (advance) sum8[i] <= sum4[2*i] + sum4[2*i+1];
        end
    endgenerate
    always @(posedge clk)
        if (advance) sum16 <= sum8[0] + sum8[1];
    assign dot_q4 = {{3{sum16[12]}}, sum16};
endmodule

`default_nettype wire
