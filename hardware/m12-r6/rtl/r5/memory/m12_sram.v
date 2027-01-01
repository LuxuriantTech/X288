`timescale 1ns/10ps
// 4096 words, eight independent single-port banks. Addresses count words.
module m12_sram #(
    parameter XOR_BANK = 0,
    parameter PORTS = 9
) (
    input clk, reset,
    input [PORTS-1:0] req_valid, req_write,
    input [12*PORTS-1:0] req_addr,
    input [32*PORTS-1:0] req_wdata,
    output [PORTS-1:0] req_ready,
    output [PORTS-1:0] rsp_valid, rsp_error,
    output [32*PORTS-1:0] rsp_rdata,
    input [PORTS-1:0] rsp_ready
);
    wire [PORTS-1:0] eligible = req_valid & (~rsp_valid | rsp_ready) &
                               {PORTS{!reset}};
    wire [PORTS-1:0] grant [0:7];
    wire [PORTS-1:0] dest [0:7];
    wire [32:0] reply [0:7];
    localparam [PORTS-1:0] ONE = 1;

    genvar b, p, k;
    generate for (b=0; b<8; b=b+1) begin: banks
        wire [PORTS-1:0] contenders;
        for (p=0; p<PORTS; p=p+1) begin: decode
            wire [11:0] addr = req_addr[12*p +: 12];
            wire [2:0] bank = addr[2:0] ^ (XOR_BANK ? addr[5:3] : 3'b000);
            assign contenders[p] = eligible[p] && bank == b;
        end

        // Per-bank round robin. Keep the priority across idle cycles.
        reg [PORTS-1:0] above, previous;
        wire [PORTS-1:0] tail = contenders & above;
        wire [PORTS-1:0] pick = |tail ? tail : contenders;
        wire [PORTS-1:0] win = pick & (~pick + ONE);
        assign grant[b] = win;
        assign dest[b] = previous;
        wire store = |(win & req_write);
        wire load = |win && !store;
        reg is_read;
        always @(posedge clk) begin
            if (reset) above <= {PORTS{1'b1}};
            else if (|win) above <= ~(win | (win - ONE));
            previous <= win;
            is_read <= load;
        end

        // The one-hot grant selects exactly one row and write payload.
        wire [8:0] row;
        wire [31:0] data;
        for (k=0; k<41; k=k+1) begin: select_bit
            wire [PORTS-1:0] bits;
            for (p=0; p<PORTS; p=p+1) begin: source
                if (k<32) assign bits[p] = req_wdata[32*p+k];
                else assign bits[p] = req_addr[12*p+3+(k-32)];
            end
            if (k<32) assign data[k] = |(bits & win);
            else assign row[k-32] = |(bits & win);
        end

        wire [31:0] q;
        wire [7:0] parity_in, parity_out, mismatch;
        for (k=0; k<8; k=k+1) begin: nibbles
            assign parity_in[k] = ^data[4*k +: 4];
            assign mismatch[k] = parity_out[k] ^ (^q[4*k +: 4]);
        end
        RM_IHPSG13_1P_512x32_c2_bm_bist u_data (
            .A_CLK(clk), .A_MEN(|win), .A_WEN(store), .A_REN(load),
            .A_ADDR(row), .A_DIN(data), .A_DOUT(q), .A_BM(32'hffffffff),
            .A_DLY(1'b1), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0),
            .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
            .A_BIST_ADDR(9'b0), .A_BIST_DIN(32'b0), .A_BIST_BM(32'b0)
        );
        RM_IHPSG13_1P_512x8_c3_bm_bist u_parity (
            .A_CLK(clk), .A_MEN(|win), .A_WEN(store), .A_REN(load),
            .A_ADDR(row), .A_DIN(parity_in), .A_DOUT(parity_out), .A_BM(8'hff),
            .A_DLY(1'b1), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0),
            .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
            .A_BIST_ADDR(9'b0), .A_BIST_DIN(8'b0), .A_BIST_BM(8'b0)
        );
        // The macros register read data. Writes return a zero acknowledgement.
        assign reply[b] = is_read ? {|mismatch, q} : 33'b0;
    end endgenerate

    // Save a blocked response on its first stalled edge. The originating
    // bank can serve another port on that edge, including a different read.
    generate for (p=0; p<PORTS; p=p+1) begin: ports
        wire [7:0] selected, accepted;
        for (b=0; b<8; b=b+1) begin: route
            assign selected[b] = dest[b][p];
            assign accepted[b] = grant[b][p];
        end
        assign req_ready[p] = |accepted;
        wire fresh = |selected;
        wire [32:0] live;
        for (k=0; k<33; k=k+1) begin: return_bit
            wire [7:0] bits;
            for (b=0; b<8; b=b+1) begin: source
                assign bits[b] = reply[b][k];
            end
            assign live[k] = |(bits & selected);
        end
        reg held;
        reg [32:0] saved;
        assign rsp_valid[p] = !reset && (held || fresh);
        assign {rsp_error[p], rsp_rdata[p*32 +: 32]} = held ? saved : live;
        always @(posedge clk) begin
            held <= rsp_valid[p] && !rsp_ready[p];
            if (fresh && !rsp_ready[p]) saved <= live;
        end
    end endgenerate
endmodule
