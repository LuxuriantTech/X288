`timescale 1ns/1ps
`default_nettype none

// Scale = FP16_RNE(max(peak / 31, 2^-24)), or 1 for an all-zero group.
// The exponent adjustment is -5 except when m >= 31*64, then -4.
module kv_scale_rne (
    input wire [14:0] peak,
    output wire [15:0] scale
);
    wire [10:0] m = {|peak[14:10],peak[9:0]};
    wire [4:0] e = peak[14:10] == 0 ? 5'd1 : peak[14:10];
    wire [4:0] desired = m >= 1984 ? 5'd4 : 5'd5;
    wire [4:0] shrink = e > desired ? desired : e-5'd1;
    wire [4:0] exponent = e-shrink;
    // Divide the rounded numerator by 31 using 32=31+1 and 1024=33*31+1.
    // No half ties are possible for an integer divided by an odd number.
    wire [15:0] n = ({5'b0,m} << shrink[2:0]) + 16'd15;
    wire [5:0] a = n[15:10];
    wire [4:0] b = n[9:5];
    wire [4:0] c = n[4:0];
    wire [6:0] rem = {1'b0,a} + {2'b0,b} + {2'b0,c};
    wire [2:0] correction = rem>=124 ? 3'd4 : rem>=93 ? 3'd3 :
                            rem>=62 ? 3'd2 : rem>=31 ? 3'd1 : 3'd0;
    wire [10:0] q = {a,5'b0} + {5'b0,a} + {6'b0,b} + {8'b0,correction};
    assign scale = peak == 0 ? 16'h3c00 : q == 0 ? 16'h0001 :
                   {1'b0,(q[10] ? exponent : 5'b0),q[9:0]};
endmodule

// Three-stage saturating integer quotient with an exact remainder.
// The input belongs to the group used to calculate scale, so its effective
// exponent is at most five greater. Smaller than scale/2 rounds to zero.
module kv_code_rne (
    input wire clk, advance,
    input wire [15:0] value, scale,
    output reg [5:0] code
);
    wire [4:0] ex = (value[14:10] == 0) ? 5'd1 : value[14:10];
    wire [4:0] es = (scale[14:10] == 0) ? 5'd1 : scale[14:10];
    wire [10:0] mx = {|value[14:10],value[9:0]};
    wire [10:0] ms = {|scale[14:10],scale[9:0]};
    // Numerator and denominator both scaled by 2, permitting exponent -1.
    wire [5:0] d = {1'b0,ex} + 6'd1 - {1'b0,es};
    wire [16:0] num = d[5] ? 17'b0 : ({6'b0,mx} << d[2:0]);
    wire [16:0] den = {5'b0,ms,1'b0};
    wire b4 = num >= (den << 4);
    wire [16:0] r4 = b4 ? num - (den << 4) : num;
    wire b3 = r4 >= (den << 3);
    reg [16:0] r3, den1;
    reg [1:0] q1;
    reg sign1;
    always @(posedge clk) if (advance) begin
        r3 <= b3 ? r4 - (den << 3) : r4;
        den1 <= den;
        q1 <= {b4,b3};
        sign1 <= value[15];
    end
    wire b2 = r3 >= (den1 << 2);
    wire [16:0] r2 = b2 ? r3 - (den1 << 2) : r3;
    wire b1 = r2 >= (den1 << 1);
    reg [16:0] r1, den2;
    reg [3:0] q2;
    reg sign2;
    always @(posedge clk) if (advance) begin
        r1 <= b1 ? r2 - (den1 << 1) : r2;
        den2 <= den1;
        q2 <= {q1,b2,b1};
        sign2 <= sign1;
    end
    wire b0 = r1 >= den2;
    wire [16:0] r0 = b0 ? r1-den2 : r1;
    wire [4:0] floor_q = {q2,b0};
    wire up = r0 > (den2 >> 1) || (r0 == (den2 >> 1) && b0);
    wire [5:0] magnitude = floor_q == 31 ? 6'd31 : {1'b0,floor_q} + up;
    always @(posedge clk) if (advance)
        code <= sign2 ? -magnitude : magnitude;
endmodule

// One 2048-bit FP16 head every eight enabled clocks. Peak search overlaps
// quantization of the previous head. NaNs and infinities return out_error.
module kv_encode (
    input wire clk, rst,
    input wire in_valid,
    output wire in_ready,
    input wire [2047:0] in_values,
    input wire in_last,
    output reg out_valid,
    input wire out_ready,
    output reg [815:0] out_head,
    output reg out_last, out_error
);
    wire advance = !out_valid || out_ready;
    reg scanning, scan_last, invalid;
    reg [2:0] scan_idx;
    reg [2047:0] front;
    wire scan_end = scanning && scan_idx == 7;
    assign in_ready = !rst && advance && (!scanning || scan_end);
    wire [255:0] slice = front[256*scan_idx +: 256];
    wire [14:0] tree [1:31];
    genvar i;
    generate
        for (i=0;i<16;i=i+1) begin : leaves
            assign tree[16+i] = slice[16*i +: 15];
        end
        for (i=1;i<16;i=i+1) begin : nodes
            assign tree[i] = tree[2*i] > tree[2*i+1] ? tree[2*i] : tree[2*i+1];
        end
    endgenerate
    reg [14:0] peak;
    wire new_group = scan_idx==0 || scan_idx==3 || scan_idx==6;
    wire [14:0] next_peak = new_group || tree[1]>peak ? tree[1] : peak;
    wire [15:0] calculated;
    kv_scale_rne scale_calc (.peak(peak), .scale(calculated));
    reg [15:0] sa, sb;

    reg quant, quant_last, quant_error;
    reg [2:0] idx;
    reg [2047:0] back;
    reg [15:0] qa, qb, qc;
    wire [15:0] active_scale = idx<3 ? qa : idx<6 ? qb : qc;
    wire [95:0] packed_codes;
    generate
        for (i=0;i<16;i=i+1) begin : lanes
            kv_code_rne lane (.clk(clk), .advance(advance),
                .value(back[16*i +: 16]), .scale(active_scale),
                .code(packed_codes[6*i +: 6]));
        end
    endgenerate

    always @(posedge clk) begin
        if (rst) begin
            scanning <= 0;
            quant <= 0;
            scan_idx <= 0;
            idx <= 0;
        end else if (advance) begin
            if (scanning) begin
                peak <= next_peak;
                scan_idx <= scan_idx+3'd1;
                invalid <= invalid || (&tree[1][14:10]);
                if (scan_idx==3) sa <= calculated;
                if (scan_idx==6) sb <= calculated;
                if (scan_end) scanning <= 0;
            end
            if (in_valid && in_ready) begin
                scanning <= 1;
                scan_last <= in_last;
                front <= in_values;
                scan_idx <= 0;
                invalid <= 0;
            end
            if (quant) begin
                if (idx==0) qc <= calculated;
                if (idx==7) quant <= 0;
                idx <= idx+3'd1;
                back <= {256'b0,back[2047:256]};
            end
            if (scan_end) begin
                back <= front;
                idx <= 0;
                quant <= 1;
                quant_last <= scan_last;
                quant_error <= invalid || (&tree[1][14:10]);
                qa <= sa;
                qb <= sb;
            end
        end
    end

    // Keep scale and destination slice aligned with the three divider stages.
    reg [2:0] valid;
    reg [20:0] meta1, meta2, meta3;
    always @(posedge clk) begin
        if (rst) begin
            valid <= 0;
            out_valid <= 0;
        end else if (advance) begin
            valid <= {valid[1:0],quant};
            meta1 <= {quant_last,quant_error,idx,active_scale};
            meta2 <= meta1;
            meta3 <= meta2;
            out_valid <= 0;
            if (valid[2]) begin
                case (meta3[18:16])
                    0: out_head[111:0]   <= {packed_codes,meta3[15:0]};
                    1: out_head[207:112] <= packed_codes;
                    2: out_head[303:208] <= packed_codes;
                    3: out_head[415:304] <= {packed_codes,meta3[15:0]};
                    4: out_head[511:416] <= packed_codes;
                    5: out_head[607:512] <= packed_codes;
                    6: out_head[719:608] <= {packed_codes,meta3[15:0]};
                    7: begin
                        out_head[815:720] <= packed_codes;
                        out_valid <= 1;
                        out_last <= meta3[20];
                        out_error <= meta3[19];
                    end
                endcase
            end
        end
    end
endmodule

`default_nettype wire
