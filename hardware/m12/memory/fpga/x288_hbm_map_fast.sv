// Alternative for the lab build. Compile in place of rtl/x288_hbm_map.sv.
// seq is unsigned, < 2^31. For S=3 the rounded reciprocal has error
// 1/(3*2^31), and for S=5 it has error 3/(5*2^33). Multiplication by
// seq leaves the error strictly below 1/S. Flooring therefore gives the
// exact quotient for this restricted input width. S=2 uses a shift.
module x288_hbm_map #(parameter integer S=3,C=48)(
    input wire [40:0] addr,
    output wire legal,
    output wire [1:0] quadrant,
    output wire [4:0] stack,
    output wire [35:0] local_byte
);
    localparam [40:0] LIMIT=(41'd4*S*C)<<30;
    wire [30:0] seq={addr[40:23],addr[20:8]};
    wire [30:0] row;
    generate
        if(S==3)begin : three
            wire [61:0] prod=seq*31'd715827883;
            assign row=prod[61:31];
        end else if(S==5)begin : five
            wire [63:0] prod=seq*31'd1717986919;
            assign row=prod[63:33];
        end else if(S==2)begin : two
            assign row=seq>>1;
        end else begin : invalid
            unsupported_stack_count configuration_error();
        end
    endgenerate
    // A valid remainder is 0..4, so only three low bits are needed.
    wire [2:0] rem3=seq[2:0]-row[2:0]*S;
    assign legal=addr<LIMIT;
    assign quadrant=addr[22:21];
    assign stack=quadrant*S+rem3;
    assign local_byte={row[27:0],addr[7:0]};
endmodule
