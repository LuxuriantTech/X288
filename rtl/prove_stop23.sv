// Independent combinational specification. Each valid lane must fit both
// limits and all its predecessors must match without an enabled stop.
`default_nettype none
module prove_stop23(
    input wire [3:0] width,
    input wire [3:0] remaining,
    input wire enable_eos,
    input wire [125:0] proposals,
    input wire [143:0] predictions,
    output wire ok
);
    wire [7:0] valid;
    wire [3:0] count;
    wire [143:0] committed;
    wire stopped, fault;
    x288_stop_commit dut(width,remaining,enable_eos,proposals,predictions,
                         valid,count,committed,stopped,fault);

    wire legal = (remaining != 0) && (width == 1 || width == 2 ||
                                      width == 4 || width == 8);
    wire [7:0] is_end, expected;
    wire [6:0] advance;
    wire [143:0] masked;
    genvar i;
    generate
        for (i=0;i<8;i=i+1) begin : lane
            wire [17:0] value = predictions[18*i +: 18];
            assign is_end[i] = enable_eos &&
                (value == 18'd151643 || value == 18'd151645);
            if (i<7) begin : compare
                assign advance[i] = (value == proposals[18*i +: 18]) && !is_end[i];
            end
            if (i==0) begin : first
                assign expected[i] = legal;
            end else begin : later
                assign expected[i] = legal && width>i && remaining>i && (&advance[i-1:0]);
            end
            assign masked[18*i +: 18] = value & {18{expected[i]}};
        end
    endgenerate
    wire [3:0] wanted = {3'b0,expected[0]} + expected[1] + expected[2] +
                        expected[3] + expected[4] + expected[5] + expected[6] + expected[7];
    assign ok = valid==expected && count==wanted && committed==masked &&
                stopped==(|(expected & is_end)) && fault==!legal;
endmodule
`default_nettype wire
