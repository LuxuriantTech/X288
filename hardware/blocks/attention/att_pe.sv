`timescale 1ns/1ps
`default_nettype none

// Sixteen unsigned two-bit products. In projection mode they serve 16
// E2M1 pairs. In attention mode they form the outer product of the four
// base-4 digits of each BF16 significand. No second multiplier on this lane.
module att_products #(parameter SHARED=1) (
    input wire clk, fp4,
    input wire [63:0] a, b,
    output wire [31:0] product,
    output wire signed [15:0] dot_q4
);
    wire [7:0] ma = {|a[14:7], a[6:0]};
    wire [7:0] mb = {|b[14:7], b[6:0]};
    wire [7:0] ea = (|a[14:7]) ? a[14:7] : 8'd1;
    wire [7:0] eb = (|b[14:7]) ? b[14:7] : 8'd1;
    wire ax = &a[14:7], bx = &b[14:7];
    wire az = ~|a[14:0], bz = ~|b[14:0];
    wire nan = (ax && |a[6:0]) || (bx && |b[6:0]) || (az && bx) || (bz && ax);
    wire [3:0] digits [0:15];
    wire signed [8:0] fixed_product [0:15];
    reg signed [10:0] fixed_rows [0:3];
    reg [9:0] rows [0:3];
    reg signed [12:0] dot2;
    reg [15:0] full2;
    reg [8:0] sum1;
    reg signed [10:0] base2;
    reg right2;
    reg [4:0] distance2;
    reg [15:0] cutoff2;
    // Compute the underflow shift during the significand reduction. In units
    // of 2^-149 the exact value is the unnormalized product times 2^(sum-119).
    wire [8:0] right1 = 9'd118 - sum1;
    wire [8:0] left1 = sum1 - 9'd119;
    wire [4:0] trim1 = sum1 < 103 ? 5'd16 : right1[4:0];
    reg [3:0] meta1, meta2;
    genvar i, j;
    generate
        for (i=0;i<16;i=i+1) begin: pair
            wire [3:0] u = a[4*i+:4], v = b[4*i+:4];
            wire [1:0] x = (SHARED && fp4) ? {|u[2:1], u[0]} : ma[2*(i%4)+:2];
            wire [1:0] y = (SHARED && fp4) ? {|v[2:1], v[0]} : mb[2*(i/4)+:2];
            assign digits[i] = x*y;
            wire [1:0] eu = u[2] ? (u[1] ? 2 : 1) : 0;
            wire [1:0] ev = v[2] ? (v[1] ? 2 : 1) : 0;
            wire [2:0] distance = {1'b0,eu} + {1'b0,ev};
            wire [8:0] mag = {5'b0,digits[i]} << distance;
            assign fixed_product[i] = (u[3]^v[3]) ? -$signed(mag) : $signed(mag);
        end
        for (j=0;j<4;j=j+1) begin: quadrant
            always @(posedge clk) begin
                rows[j] <= ({6'b0,digits[4*j]} + {4'b0,digits[4*j+1],2'b0})
                         + ({2'b0,digits[4*j+2],4'b0} + {digits[4*j+3],6'b0});
                fixed_rows[j] <= (fixed_product[4*j] + fixed_product[4*j+1])
                               + (fixed_product[4*j+2] + fixed_product[4*j+3]);
            end
        end
    endgenerate
    always @(posedge clk) begin
        sum1 <= {1'b0,ea} + {1'b0,eb};
        base2 <= $signed({2'b0,sum1}) - 11'sd126;
        right2 <= sum1 < 119;
        distance2 <= sum1 < 119 ? trim1 : left1[4:0];
        cutoff2 <= (16'd1 << trim1) - 16'd1;
        meta1 <= {a[15]^b[15], nan, ax || bx, az || bz};
        meta2 <= meta1;
        dot2 <= (fixed_rows[0]+fixed_rows[1]) + (fixed_rows[2]+fixed_rows[3]);
        full2 <= ({6'b0,rows[0]} + {4'b0,rows[1],2'b0})
               + ({2'b0,rows[2],4'b0} + {rows[3],6'b0});
    end
    assign dot_q4 = SHARED ? {{3{dot2[12]}},dot2} : 16'b0;

    // Exact normal significand (<=16 bits).
    // For gradual underflow, align first, then round the discarded bits once.
    function automatic [19:0] normalize(input [15:0] value);
        reg [15:0] t;
        reg [3:0] n;
        begin
            t = value;
            n[3] = ~|t[15:8];  if (n[3]) t = t << 8;
            n[2] = ~|t[15:12]; if (n[2]) t = t << 4;
            n[1] = ~|t[15:14]; if (n[1]) t = t << 2;
            n[0] = ~t[15];     if (n[0]) t = t << 1;
            normalize = {n,t};
        end
    endfunction
    wire [19:0] norm = normalize(full2);
    wire signed [10:0] exponent = base2 - $signed({7'b0,norm[19:16]});
    wire [15:0] kept = full2 >> distance2;
    wire sticky = |(full2 & cutoff2);
    wire [15:0] rounded = {1'b0,kept[15:1]} + (kept[0] && (sticky || kept[1]));
    wire [23:0] tiny = right2 ? {8'b0,rounded} : ({8'b0,full2} << distance2);
    wire sign2 = meta2[3];
    reg [31:0] result;
    always @(posedge clk) begin
        if (meta2[2]) result <= 32'h7fc00000;
        else if (meta2[1]) result <= {sign2,8'hff,23'b0};
        else if (meta2[0]) result <= {sign2,31'b0};
        else if (exponent >= 255) result <= {sign2,8'hff,23'b0};
        else if (exponent < 1) result <= {sign2,7'b0,tiny};
        else result <= {sign2,exponent[7:0],norm[14:0],8'b0};
    end
    assign product = result;
endmodule

// Accept one operation at every edge. Two distinct result ports, no stalls.
// FP4 returns the unscaled signed integer consumed by fp4_scale.
// BF16 returns RNE(acc + balanced_tree(RNE(a_j*b_j))). Lanes 1, 2 or 4.
`ifndef ATT_LANES
`define ATT_LANES 4
`endif
module att_pe #(parameter LANES=`ATT_LANES) (
    input wire clk, rst, issue, fp4,
    input wire [63:0] a, b,
    input wire [31:0] acc,
    output wire fp4_valid,
    output wire signed [15:0] dot_q4,
    output wire bf_valid,
    output wire [31:0] y
);
    localparam MATCH = 3 + 4*$clog2(LANES);
    localparam LAT = MATCH + 4;
    reg [LAT-1:0] valid;
    reg [1:0] valid4;
    reg [31:0] align [0:MATCH-1];
    integer t;
    always @(posedge clk) begin
        valid <= rst ? 0 : {valid[LAT-2:0],issue && !fp4};
        valid4 <= rst ? 0 : {valid4[0],issue && fp4};
        align[0] <= acc;
        for (t=1;t<MATCH;t=t+1) align[t] <= align[t-1];
    end
    assign fp4_valid = valid4[1];
    assign bf_valid = valid[LAT-1];
    wire [31:0] prod [0:3];
    wire [31:0] left, right, subtotal;
    genvar i;
    generate
        for (i=0;i<LANES;i=i+1) begin: lanes
            wire signed [15:0] raw;
            att_products #(.SHARED(i==0)) p(
                .clk(clk), .fp4(fp4), .a(a >> (16*i)), .b(b >> (16*i)),
                .product(prod[i]), .dot_q4(raw));
            if (i==0) assign dot_q4 = raw;
        end
        if (LANES>=2) begin: pair01
            xadd_pipe p01(.clk(clk), .a(prod[0]), .b(prod[1]), .y(left));
        end
        if (LANES==4) begin: tree
            xadd_pipe p23(.clk(clk), .a(prod[2]), .b(prod[3]), .y(right));
            xadd_pipe root(.clk(clk), .a(left), .b(right), .y(subtotal));
        end else if (LANES==2) assign subtotal = left;
        else assign subtotal = prod[0];
    endgenerate
    xadd_pipe finish(.clk(clk), .a(align[MATCH-1]), .b(subtotal), .y(y));
endmodule
`default_nettype wire
