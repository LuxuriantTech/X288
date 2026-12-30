`timescale 1ns/1ps
`default_nettype none

// Combinational binary32 multiplication, nearest-even, gradual underflow.
// The cluster owns the timing registers. NaNs are canonicalized, no flags.
module xmul (
    input  wire [31:0] a,
    input  wire [31:0] b,
    output wire [31:0] y
);
    wire sign_y = a[31] ^ b[31];
    wire az = ~|a[30:0];
    wire bz = ~|b[30:0];
    wire ax = &a[30:23];
    wire bx = &b[30:23];
    wire nan_y = (ax && (|a[22:0])) || (bx && (|b[22:0])) ||
                 (ax && bz) || (bx && az);

    // A finite magnitude is m * 2**(e-150), with e=1 for subnormals.
    wire [23:0] ma = {|a[30:23], a[22:0]};
    wire [23:0] mb = {|b[30:23], b[22:0]};
    wire [7:0] ea = (|a[30:23]) ? a[30:23] : 8'd1;
    wire [7:0] eb = (|b[30:23]) ? b[30:23] : 8'd1;
    // Normalize the operands in parallel. For zero the result is bypassed.
    function automatic [28:0] normalize(input [23:0] m);
        reg [23:0] v;
        reg [4:0] count;
        begin
            v = m;
            count[4] = ~|v[23:8];
            if (count[4]) v = v << 16;
            count[3] = ~|v[23:16];
            if (count[3]) v = v << 8;
            count[2] = ~|v[23:20];
            if (count[2]) v = v << 4;
            count[1] = ~|v[23:22];
            if (count[1]) v = v << 2;
            count[0] = ~v[23];
            if (count[0]) v = v << 1;
            normalize = {count, v};
        end
    endfunction

    wire [28:0] na = normalize(ma);
    wire [28:0] nb = normalize(mb);
    wire [47:0] product = na[23:0] * nb[23:0];
    wire signed [10:0] exponent = $signed({3'b0, ea}) + $signed({3'b0, eb})
                                - 11'sd127 - $signed({6'b0, na[28:24]})
                                - $signed({6'b0, nb[28:24]});
    wire signed [10:0] gap = 11'sd1 - exponent;
    // The subnormal shift depends only on the normalized input exponents.
    // Keep both alignments available without waiting for the product carry.
    wire [4:0] shift = (gap >= 26) ? 5'd26 : gap[4:0];
    wire [25:0] head = product[47:22];
    wire [25:0] small_head = head >> shift;
    wire [25:0] lost_mask = (26'd1 << shift) - 26'd1;
    wire [24:0] kept = (exponent < 1) ? small_head[24:0]
                       : product[47] ? product[47:23] : product[46:22];
    wire sticky = (|product[21:0]) || ((exponent < 1) ? (|(head & lost_mask))
                                                  : (product[47] && product[22]));
    wire increment = kept[0] && (sticky || kept[1]);
    wire [24:0] rounded = {1'b0, kept[24:1]} + {24'b0, increment};
    // At most one exponent carry: (2 - 2^-23)^2 / 2 rounds below 2.
    wire [8:0] final_exp = (exponent < 1)
                         ? {8'b0, rounded[23]}
                         : rounded[24] ? exponent[8:0] + 9'd1
                         : exponent[8:0] + {8'b0, product[47]};

    assign y = nan_y           ? 32'h7fc00000 :
               (ax || bx)      ? {sign_y, 8'hff, 23'b0} :
               (az || bz)      ? {sign_y, 31'b0} :
               final_exp >= 255 ? {sign_y, 8'hff, 23'b0} :
                                 {sign_y, final_exp[7:0], rounded[22:0]};
endmodule

`default_nettype wire
