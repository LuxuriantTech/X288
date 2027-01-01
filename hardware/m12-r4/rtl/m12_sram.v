// Five independent clients share four single-access synchronous banks.
// Each accepted request produces one reply in the following cycle.
module m12_sram #(
    parameter XOR_BANK = 0
) (
    input clk, reset,
    input [4:0] req_valid, req_write,
    input [59:0] req_addr,
    input [159:0] req_wdata,
    output [4:0] req_ready,
    output [4:0] rsp_valid, rsp_error,
    output [159:0] rsp_rdata,
    input [4:0] rsp_ready
);
    wire [4:0] eligible = req_valid & (~rsp_valid | rsp_ready) & {5{!reset}};
    wire [4:0] grant [0:3];
    wire [32:0] reply [0:3];
    wire [4:0] dest [0:3];
    assign req_ready = grant[0] | grant[1] | grant[2] | grant[3];

    genvar b, p;
    generate for (b=0; b<4; b=b+1) begin: banks
        reg [32:0] mem [0:1023];
        reg [32:0] q;
        reg is_read;
        wire [4:0] contenders;
        for (p=0; p<5; p=p+1) begin: decode
            wire [11:0] addr = req_addr[p*12 +: 12];
            wire [1:0] bank = addr[1:0] ^ (XOR_BANK ? addr[3:2] : 2'b00);
            assign contenders[p] = eligible[p] && bank == b;
        end

        // Prefer indices above the last winner, wrapping if necessary.
        // Isolating the least significant set bit gives one hot or zero.
        reg [4:0] above, previous;
        wire [4:0] tail = contenders & above;
        wire [4:0] pick = |tail ? tail : contenders;
        wire [4:0] win = pick & (~pick + 5'd1);
        assign grant[b] = win;
        assign dest[b] = previous;
        always @(posedge clk) begin
            if (reset) above <= 5'b11111;
            else if (|win) above <= ~(win | (win - 5'd1));
            previous <= win;
        end

        // Both directions use the same physical address and never overlap.
        wire [9:0] row = ({10{win[0]}} & req_addr[11:2]) |
                         ({10{win[1]}} & req_addr[23:14]) |
                         ({10{win[2]}} & req_addr[35:26]) |
                         ({10{win[3]}} & req_addr[47:38]) |
                         ({10{win[4]}} & req_addr[59:50]);
        wire [31:0] data = ({32{win[0]}} & req_wdata[31:0]) |
                           ({32{win[1]}} & req_wdata[63:32]) |
                           ({32{win[2]}} & req_wdata[95:64]) |
                           ({32{win[3]}} & req_wdata[127:96]) |
                           ({32{win[4]}} & req_wdata[159:128]);
        wire store = |(win & req_write);
        wire load = |win && !store;
        always @(posedge clk) begin
            if (store) mem[row] <= {^data, data};
            if (load) q <= mem[row];
            is_read <= load;
        end
        assign reply[b] = is_read ? {^q, q[31:0]} : 33'b0;
    end endgenerate

    // On the first stalled edge, save the reply locally. The bank can
    // immediately serve a different port, even if this client never pops.
    generate for (p=0; p<5; p=p+1) begin: ports
        reg held;
        reg [32:0] saved;
        wire fresh = dest[0][p] | dest[1][p] | dest[2][p] | dest[3][p];
        wire [32:0] live = ({33{dest[0][p]}} & reply[0]) |
                           ({33{dest[1][p]}} & reply[1]) |
                           ({33{dest[2][p]}} & reply[2]) |
                           ({33{dest[3][p]}} & reply[3]);
        assign rsp_valid[p] = !reset && (held || fresh);
        assign {rsp_error[p], rsp_rdata[p*32 +: 32]} = held ? saved : live;
        always @(posedge clk) begin
            held <= rsp_valid[p] && !rsp_ready[p];
            if (fresh && !rsp_ready[p]) saved <= live;
        end
    end endgenerate
endmodule
