// One pipelined BF16 x BF16 + FP32 lane. See README for the numerical domain.
// Internal exponent is unbiased e + 256. Zero uses a separate sentinel e'=0.
module m12_bf16_mac (
    input clk, reset, in_valid,
    input [15:0] a, b,
    input [31:0] c,
    output reg out_valid,
    output reg [31:0] result,
    output reg [3:0] flags
);
    wire [7:0] ea = a[14:7];
    wire [7:0] eb = b[14:7];
    wire [7:0] ec = c[30:23];
    wire unsupported = (&ea) || (&eb) || (&ec) ||
                       (ea == 0 && |a[6:0]) || (eb == 0 && |b[6:0]) ||
                       (ec == 0 && |c[22:0]);
    wire [15:0] product = {1'b1,a[6:0]} * {1'b1,b[6:0]};
    wire pzero = ea == 0 || eb == 0;
    reg v1, v2, v3, bad1, bad2, bad3;
    reg ps1, cs1;
    reg [9:0] pe1, ce1;
    reg [26:0] pm1, cm1;

    // Stage 1. The 16-bit integer product is exact. Both normalized
    // significands use 24 value bits followed by guard, round and sticky.
    always @(posedge clk) begin
        v1 <= !reset && in_valid;
        bad1 <= unsupported;
        ps1 <= a[15] ^ b[15];
        cs1 <= c[31];
        pe1 <= pzero ? 0 : 10'd2 + ea + eb + product[15];
        ce1 <= ec == 0 ? 0 : 10'd129 + ec;
        pm1 <= pzero ? 0 : product[15] ? {product,11'd0} : {product[14:0],12'd0};
        cm1 <= ec == 0 ? 0 : {1'b1,c[22:0],3'b0};
    end

    // Stage 2. Compare magnitudes, align the smaller one, jam discarded
    // bits into its low bit. A gap of 27 or more contributes only sticky.
    wire p_larger = {pe1,pm1} >= {ce1,cm1};
    wire [9:0] gap = p_larger ? pe1 - ce1 : ce1 - pe1;
    wire [4:0] shift = gap >= 27 ? 5'd27 : gap[4:0];
    wire [26:0] smaller = p_larger ? cm1 : pm1;
    wire [53:0] aligned = {smaller,27'd0} >> shift;
    reg [26:0] large2, small2;
    reg [9:0] e2, e3;
    reg sign2, sign3, sub2;
    always @(posedge clk) begin
        v2 <= !reset && v1;
        bad2 <= bad1;
        sign2 <= p_larger ? ps1 : cs1;
        sub2 <= ps1 ^ cs1;
        e2 <= p_larger ? pe1 : ce1;
        large2 <= p_larger ? pm1 : cm1;
        small2 <= {aligned[53:28],|aligned[27:0]};
    end

    // Stage 3. Magnitude subtraction cannot go negative. Severe cancellation
    // requires an exponent gap <= 1, for which the alignment is lossless.
    reg [27:0] sum3;
    always @(posedge clk) begin
        v3 <= !reset && v2;
        bad3 <= bad2;
        sign3 <= sign2;
        e3 <= e2;
        sum3 <= sub2 ? large2 - small2 : large2 + small2;
    end

    // Stage 4. Normalize, round once to nearest with ties to even, flag.
    wire [26:0] m0 = sum3[27] ? {sum3[27:2],|sum3[1:0]} : sum3[26:0];
    wire z16 = !(|m0[26:11]);
    wire [26:0] m1 = z16 ? m0 << 16 : m0;
    wire z8 = !(|m1[26:19]);
    wire [26:0] m2 = z8 ? m1 << 8 : m1;
    wire z4 = !(|m2[26:23]);
    wire [26:0] m3 = z4 ? m2 << 4 : m2;
    wire z2 = !(|m3[26:25]);
    wire [26:0] m4 = z2 ? m3 << 2 : m3;
    wire z1 = !m4[26];
    wire [26:0] norm = z1 ? m4 << 1 : m4;
    wire [4:0] left = {z16,z8,z4,z2,z1};
    wire [9:0] normalized_e = e3 + sum3[27] - left;
    wire round_up = norm[2] && (norm[3] || (|norm[1:0]));
    wire [24:0] rounded = {1'b0,norm[26:3]} + round_up;
    wire [9:0] rounded_e = normalized_e + rounded[24];
    wire [7:0] encoded_e = rounded_e - 10'd129;
    always @(posedge clk) begin
        out_valid <= !reset && v3;
        if (bad3) begin
            result <= 0;
            flags <= 4'b1000;
        end else if (sum3 == 0) begin
            result <= 0;
            flags <= 0;
        end else if (normalized_e < 130) begin
            result <= 0;
            flags <= 4'b0011;
        end else if (rounded_e > 383) begin
            result <= 0;
            flags <= 4'b0101;
        end else begin
            result <= {sign3,encoded_e,rounded[22:0]};
            flags <= {3'b0, |norm[2:0]};
        end
    end
endmodule
