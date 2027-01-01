// SPDX-License-Identifier: Apache-2.0
// An elastic scatter slot. The next frame word can replace the last granted
// word on the same edge. An interrupted group retries only the missing banks.
`timescale 1ns/10ps
module m12_dma(
    input wire clk, reset, in_valid, in_last,
    input wire [31:0] in_data,
    output wire in_ready,
    output reg [31:0] pending,
    output reg [8:0] addr,
    output wire [511:0] data,
    input wire [31:0] grant,
    output reg [10:0] committed,
    output reg error
);
    reg [10:0] received;
    reg [31:0] held;
    reg is_x;
    wire [31:0] remain = pending & ~grant;
    wire drain = |pending && !(|remain);
    wire [10:0] wi = received-11'd64;
    assign in_ready = !reset && !error && received<1088 && !(|remain);
    genvar i;
    generate for(i=0;i<32;i=i+1) begin: scatter
        wire [7:0] q = held[8*(i%4)+:8];
        assign data[16*i+:16] = is_x ? held[16*(i%2)+:16] :
                                {{4{q[7]}},q[7:4],{4{q[3]}},q[3:0]};
    end endgenerate
    always @(posedge clk) begin
        if(reset) begin
            received<=0; committed<=0; pending<=0; addr<=0;
            held<=0; error<=0; is_x<=0;
        end else begin
            pending<=remain;
            if(drain) committed<=committed+1'b1;
            if(in_valid && in_ready) begin
                if(in_last!=(received==1087)) error<=1;
                else begin
                    held<=in_data;
                    received<=received+1'b1;
                    is_x<=received<64;
                    if(received<64) begin
                        addr<={7'b0,received[5:4]};
                        pending<=32'h3 << {received[3:0],1'b0};
                    end else begin
                        addr<={2'b01,wi[9:3]};
                        pending<=32'hf << {wi[2:0],2'b00};
                    end
                end
            end
        end
    end
endmodule
