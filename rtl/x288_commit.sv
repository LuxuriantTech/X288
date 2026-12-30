// Combinational selection for up to eight 18-bit token predictions.
// A block commits every verified prefix token plus the first replacement,
// or the last target token when all earlier proposals match.
// The source must already have checked token IDs and causal ordering.
`default_nettype none
module x288_commit (
    input wire [3:0] width,
    input wire [3:0] remaining,
    input wire [125:0] proposals,
    input wire [143:0] predictions,
    output reg [7:0] valid,
    output reg [3:0] count,
    output reg [143:0] committed,
    output wire fault
);
    assign fault = (remaining == 0) ||
                   !(width == 1 || width == 2 || width == 4 || width == 8);
    integer i;
    reg running;
    always @* begin
        valid = 0;
        count = 0;
        committed = 0;
        running = !fault;
        for (i=0; i<8; i=i+1) begin
            if (running && i<width && i<remaining) begin
                valid[i] = 1;
                count = count + 1'b1;
                committed[18*i +: 18] = predictions[18*i +: 18];
            end
            if (i<7)
                running = running && (proposals[18*i +: 18] == predictions[18*i +: 18]);
        end
    end
endmodule
`default_nettype wire
