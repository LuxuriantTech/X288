// SPDX-License-Identifier: Apache-2.0
// X288 M12 R8. Single outstanding row. Lane zero occupies the low bits.
`timescale 1ns/10ps
`default_nettype none
module m12_math(
    input wire clk, reset, in_valid,
    output wire in_ready,
    input wire is_soft,
    input wire [2:0] query,
    input wire [255:0] row_data,
    output wire out_valid,
    input wire out_ready,
    output wire [255:0] out_data
);
    localparam [3:0] IDLE=0, SUM=1, FLUSH=2, ROOT=3, CEIL=4, SCALE=5,
                     PEAK=6, MASS=7, LOAD=8, DIVIDE=9, DONE=10;
    reg [3:0] state;
    reg [5:0] step;
    reg [255:0] ring;
    reg [19:0] den;
    reg [2:0] last;
    reg signed [15:0] peak;
    reg mode;
    reg [63:0] probs;

    assign in_ready = state==IDLE && !reset;
    assign out_valid = state==DONE && !reset;
    assign out_data = mode ? {192'b0,probs} : ring;

    // Integer root prefix q. Invariant after j steps:
    // r = 8 * 4^j - den*q*q, p = den*q. Append a bit by trial subtraction.
    reg [48:0] r;
    reg [46:0] p;
    reg [34:0] gain;
    wire [49:0] trial = ({1'b0,r} << 2) - ({3'b0,p} << 2) - {30'b0,den};
    wire take = !trial[49];

    // Two shared unsigned multipliers, used first for x*x, then for |x|*gain.
    // The true scaled magnitude is below 182, so only 8+29 bits are needed.
    reg [36:0] product0, product1;
    reg [1:0] signs;
    function automatic [7:0] magnitude(input [7:0] x);
        magnitude = x[7] ? -x : x;
    endfunction
    function automatic [7:0] rounded(input [36:0] x, input neg);
        reg [7:0] m;
        begin
            m = x[36:29] + {7'b0,x[28]};
            if (m[7]) m=8'd127;
            rounded = neg ? -m : m;
        end
    endfunction
    wire [7:0] a0 = magnitude(ring[7:0]);
    wire [7:0] a1 = magnitude(ring[15:8]);
    wire [34:0] b0 = state==SUM ? {27'b0,a0} : gain;
    wire [34:0] b1 = state==SUM ? {27'b0,a1} : gain;
    wire [19:0] sum_next = den + {5'b0,product0[14:0]} + {5'b0,product1[14:0]};

    // R7 exponential table. Gaps of 178 or more map to zero.
    function automatic [14:0] exp_q(input [7:0] index);
        case (index)
            8'd0: exp_q=15'd32767;
            8'd1: exp_q=15'd30782;
            8'd2: exp_q=15'd28917;
            8'd3: exp_q=15'd27165;
            8'd4: exp_q=15'd25519;
            8'd5: exp_q=15'd23973;
            8'd6: exp_q=15'd22520;
            8'd7: exp_q=15'd21156;
            8'd8: exp_q=15'd19874;
            8'd9: exp_q=15'd18670;
            8'd10: exp_q=15'd17539;
            8'd11: exp_q=15'd16476;
            8'd12: exp_q=15'd15478;
            8'd13: exp_q=15'd14540;
            8'd14: exp_q=15'd13659;
            8'd15: exp_q=15'd12832;
            8'd16: exp_q=15'd12054;
            8'd17: exp_q=15'd11324;
            8'd18: exp_q=15'd10638;
            8'd19: exp_q=15'd9993;
            8'd20: exp_q=15'd9388;
            8'd21: exp_q=15'd8819;
            8'd22: exp_q=15'd8285;
            8'd23: exp_q=15'd7783;
            8'd24: exp_q=15'd7311;
            8'd25: exp_q=15'd6868;
            8'd26: exp_q=15'd6452;
            8'd27: exp_q=15'd6061;
            8'd28: exp_q=15'd5694;
            8'd29: exp_q=15'd5349;
            8'd30: exp_q=15'd5025;
            8'd31: exp_q=15'd4721;
            8'd32: exp_q=15'd4435;
            8'd33: exp_q=15'd4166;
            8'd34: exp_q=15'd3913;
            8'd35: exp_q=15'd3676;
            8'd36: exp_q=15'd3454;
            8'd37: exp_q=15'd3244;
            8'd38: exp_q=15'd3048;
            8'd39: exp_q=15'd2863;
            8'd40: exp_q=15'd2690;
            8'd41: exp_q=15'd2527;
            8'd42: exp_q=15'd2374;
            8'd43: exp_q=15'd2230;
            8'd44: exp_q=15'd2095;
            8'd45: exp_q=15'd1968;
            8'd46: exp_q=15'd1849;
            8'd47: exp_q=15'd1737;
            8'd48: exp_q=15'd1631;
            8'd49: exp_q=15'd1533;
            8'd50: exp_q=15'd1440;
            8'd51: exp_q=15'd1352;
            8'd52: exp_q=15'd1271;
            8'd53: exp_q=15'd1194;
            8'd54: exp_q=15'd1121;
            8'd55: exp_q=15'd1053;
            8'd56: exp_q=15'd989;
            8'd57: exp_q=15'd930;
            8'd58: exp_q=15'd873;
            8'd59: exp_q=15'd820;
            8'd60: exp_q=15'd771;
            8'd61: exp_q=15'd724;
            8'd62: exp_q=15'd680;
            8'd63: exp_q=15'd639;
            8'd64: exp_q=15'd600;
            8'd65: exp_q=15'd564;
            8'd66: exp_q=15'd530;
            8'd67: exp_q=15'd498;
            8'd68: exp_q=15'd467;
            8'd69: exp_q=15'd439;
            8'd70: exp_q=15'd412;
            8'd71: exp_q=15'd387;
            8'd72: exp_q=15'd364;
            8'd73: exp_q=15'd342;
            8'd74: exp_q=15'd321;
            8'd75: exp_q=15'd302;
            8'd76: exp_q=15'd283;
            8'd77: exp_q=15'd266;
            8'd78: exp_q=15'd250;
            8'd79: exp_q=15'd235;
            8'd80: exp_q=15'd221;
            8'd81: exp_q=15'd207;
            8'd82: exp_q=15'd195;
            8'd83: exp_q=15'd183;
            8'd84: exp_q=15'd172;
            8'd85: exp_q=15'd162;
            8'd86: exp_q=15'd152;
            8'd87: exp_q=15'd143;
            8'd88: exp_q=15'd134;
            8'd89: exp_q=15'd126;
            8'd90: exp_q=15'd118;
            8'd91: exp_q=15'd111;
            8'd92: exp_q=15'd104;
            8'd93: exp_q=15'd98;
            8'd94: exp_q=15'd92;
            8'd95: exp_q=15'd86;
            8'd96: exp_q=15'd81;
            8'd97: exp_q=15'd76;
            8'd98: exp_q=15'd72;
            8'd99: exp_q=15'd67;
            8'd100: exp_q=15'd63;
            8'd101: exp_q=15'd59;
            8'd102: exp_q=15'd56;
            8'd103: exp_q=15'd52;
            8'd104: exp_q=15'd49;
            8'd105: exp_q=15'd46;
            8'd106: exp_q=15'd43;
            8'd107: exp_q=15'd41;
            8'd108: exp_q=15'd38;
            8'd109: exp_q=15'd36;
            8'd110: exp_q=15'd34;
            8'd111: exp_q=15'd32;
            8'd112: exp_q=15'd30;
            8'd113: exp_q=15'd28;
            8'd114: exp_q=15'd26;
            8'd115: exp_q=15'd25;
            8'd116: exp_q=15'd23;
            8'd117: exp_q=15'd22;
            8'd118: exp_q=15'd21;
            8'd119: exp_q=15'd19;
            8'd120: exp_q=15'd18;
            8'd121: exp_q=15'd17;
            8'd122: exp_q=15'd16;
            8'd123: exp_q=15'd15;
            8'd124: exp_q=15'd14;
            8'd125: exp_q=15'd13;
            8'd126: exp_q=15'd12;
            8'd127: exp_q=15'd12;
            8'd128: exp_q=15'd11;
            8'd129: exp_q=15'd10;
            8'd130: exp_q=15'd10;
            8'd131: exp_q=15'd9;
            8'd132: exp_q=15'd9;
            8'd133: exp_q=15'd8;
            8'd134: exp_q=15'd8;
            8'd135: exp_q=15'd7;
            8'd136: exp_q=15'd7;
            8'd137: exp_q=15'd6;
            8'd138: exp_q=15'd6;
            8'd139: exp_q=15'd6;
            8'd140: exp_q=15'd5;
            8'd141: exp_q=15'd5;
            8'd142: exp_q=15'd5;
            8'd143: exp_q=15'd4;
            8'd144: exp_q=15'd4;
            8'd145: exp_q=15'd4;
            8'd146: exp_q=15'd4;
            8'd147: exp_q=15'd3;
            8'd148: exp_q=15'd3;
            8'd149: exp_q=15'd3;
            8'd150: exp_q=15'd3;
            8'd151: exp_q=15'd3;
            8'd152: exp_q=15'd2;
            8'd153: exp_q=15'd2;
            8'd154: exp_q=15'd2;
            8'd155: exp_q=15'd2;
            8'd156: exp_q=15'd2;
            8'd157: exp_q=15'd2;
            8'd158: exp_q=15'd2;
            8'd159: exp_q=15'd2;
            8'd160: exp_q=15'd1;
            8'd161: exp_q=15'd1;
            8'd162: exp_q=15'd1;
            8'd163: exp_q=15'd1;
            8'd164: exp_q=15'd1;
            8'd165: exp_q=15'd1;
            8'd166: exp_q=15'd1;
            8'd167: exp_q=15'd1;
            8'd168: exp_q=15'd1;
            8'd169: exp_q=15'd1;
            8'd170: exp_q=15'd1;
            8'd171: exp_q=15'd1;
            8'd172: exp_q=15'd1;
            8'd173: exp_q=15'd1;
            8'd174: exp_q=15'd1;
            8'd175: exp_q=15'd1;
            8'd176: exp_q=15'd1;
            8'd177: exp_q=15'd1;
            default: exp_q=15'd0;
        endcase
    endfunction
    wire signed [15:0] score = ring[15:0];
    wire [15:0] gap = peak - score;
    wire [14:0] weight_q = (step[2:0]<=last && gap[15:8]==0) ? exp_q(gap[7:0]) : 15'd0;

    // Two restoring dividers. Each quotient is at most 127.
    reg [23:0] divisor, rem0, rem1;
    reg [6:0] q0, q1;
    wire [24:0] diff0 = {1'b0,rem0} - {1'b0,divisor};
    wire [24:0] diff1 = {1'b0,rem1} - {1'b0,divisor};
    wire [6:0] next0 = {q0[5:0],!diff0[24]};
    wire [6:0] next1 = {q1[5:0],!diff1[24]};
    function automatic [23:0] numerator(input [14:0] n, input [17:0] total);
        numerator = {2'b0,n,7'b0} - {9'b0,n} + {7'b0,total[17:1]};
    endfunction

    always @(posedge clk) begin
        if (reset) state <= IDLE;
        else begin
            if (state==SUM || state==SCALE) begin
                product0 <= a0*b0;
                product1 <= a1*b1;
                signs <= {ring[15],ring[7]};
            end
            case (state)
                IDLE: if (in_valid) begin
                    ring <= row_data;
                    mode <= is_soft;
                    last <= query;
                    step <= 0;
                    peak <= 16'sh8000;
                    den <= is_soft ? 20'd0 : 20'd32;
                    state <= is_soft ? PEAK : SUM;
                end
                SUM: begin
                    ring <= {ring[15:0],ring[255:16]};
                    if (step!=0) den <= sum_next;
                    step <= step+1'b1;
                    if (step==15) state <= FLUSH;
                end
                FLUSH: begin
                    den <= sum_next;
                    r <= 49'd8;
                    p <= 0;
                    gain <= 0;
                    step <= 0;
                    state <= ROOT;
                end
                ROOT: begin
                    gain <= {gain[33:0],take};
                    r <= take ? trial[48:0] : r << 2;
                    p <= (p << 1) + (take ? {27'b0,den} : 47'd0);
                    step <= step+1'b1;
                    if (step==34) state <= CEIL;
                end
                CEIL: begin
                    gain <= gain + {{34{1'b0}},|r};
                    step <= 0;
                    state <= SCALE;
                end
                SCALE: begin
                    ring <= {rounded(product1,signs[1]),rounded(product0,signs[0]),ring[255:16]};
                    step <= step+1'b1;
                    if (step==16) state <= DONE;
                end
                PEAK: begin
                    if (step[2:0]<=last && score>peak) peak <= score;
                    ring[127:0] <= {ring[15:0],ring[127:16]};
                    step <= step+1'b1;
                    if (step==7) begin state <= MASS; step <= 0; end
                end
                MASS: begin
                    ring[127:0] <= {1'b0,weight_q,ring[127:16]};
                    den <= den + {5'b0,weight_q};
                    step <= step+1'b1;
                    if (step==7) begin state <= LOAD; step <= 0; end
                end
                LOAD: begin
                    rem0 <= numerator(ring[14:0],den[17:0]);
                    rem1 <= numerator(ring[30:16],den[17:0]);
                    divisor <= {den[17:0],6'b0};
                    ring[127:0] <= {32'b0,ring[127:32]};
                    step <= step+1'b1;
                    state <= DIVIDE;
                end
                DIVIDE: begin
                    q0 <= next0;
                    q1 <= next1;
                    if (!diff0[24]) rem0 <= diff0[23:0];
                    if (!diff1[24]) rem1 <= diff1[23:0];
                    divisor <= divisor >> 1;
                    step <= step+1'b1;
                    if (step[2:0]==7) begin
                        probs <= {1'b0,next1,1'b0,next0,probs[63:16]};
                        state <= step==31 ? DONE : LOAD;
                    end
                end
                DONE: if (out_ready) state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
