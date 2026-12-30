// Stop-aware extension to the existing selection block. The caller supplies
// causally ordered, range-checked predictions. Only an emitted EOS may stop.
`timescale 1ns/1ps
`default_nettype none
module x288_stop_commit (
    input wire [3:0] width,
    input wire [3:0] remaining,
    input wire enable_eos,
    input wire [125:0] proposals,
    input wire [143:0] predictions,
    output wire [7:0] valid,
    output wire [3:0] count,
    output wire [143:0] committed,
    output wire stopped,
    output wire fault
);
    wire [7:0] eos;
    genvar lane;
    generate
        for (lane=0; lane<8; lane=lane+1) begin : end_tests
            wire [17:0] token = predictions[18*lane +: 18];
            assign eos[lane] = enable_eos &&
                ((token == 18'd151643) || (token == 18'd151645));
        end
    endgenerate

    // Saturation at 15 is sufficient for an eight-position verifier. Bound the
    // horizon at the earliest possible stop. A correction can end it earlier.
    integer j;
    reg [3:0] bound;
    always @* begin
        bound = remaining;
        for (j=7; j>=0; j=j-1)
            if (eos[j] && (j < remaining))
                bound = j[3:0]+4'd1;
    end
    x288_commit select_tokens(
        .width(width),.remaining(bound),.proposals(proposals),.predictions(predictions),
        .valid(valid),.count(count),.committed(committed),.fault(fault)
    );
    assign stopped = |(valid & eos);
endmodule
`default_nettype wire
