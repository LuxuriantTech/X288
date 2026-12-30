`timescale 1ns/1ps
`default_nettype none
// Logical 64-bit word addresses. Lanes 0..7,9..16 read codes, 8 and 17 read scales.
// The low five address bits select a bank, the upper eleven select its word.
module panel_addr(
    input  wire         slot,
    input  wire [5:0]   k_group,
    input  wire [3:0]   step,
    output wire [287:0] addresses
);
    wire [15:0] base = slot ? 16'd18432 : 16'd0;
    genvar i;
    generate
        for (i=0; i<18; i=i+1) begin: lanes
            localparam integer op = i/9;
            localparam integer lane = i%9;
            localparam [15:0] offset = op*9216;
            if (lane == 8) begin: scale
                localparam [5:0] mask = 16 + op;
                assign addresses[16*i +: 16] =
                    base + offset + 16'd8192 + {6'b0,step,k_group ^ mask};
            end else begin: coeff
                localparam [5:0] mask = 8*op + lane;
                localparam [2:0] position = lane;
                assign addresses[16*i +: 16] =
                    base + offset + {3'b0,step,position,k_group ^ mask};
            end
        end
    endgenerate
endmodule
`default_nettype wire
