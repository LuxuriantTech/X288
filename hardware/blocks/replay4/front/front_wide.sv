`timescale 1ns/1ps
`default_nettype none
// Local, in-order descriptor front end for one replay4 array.
// One live set of page sums. Never issue past an unacknowledged completion.
module replay_front_wide #(parameter D=32) (
    input wire clk, rst,
    input wire submit_valid, output wire submit_ready, input wire [191:0] instruction,
    output wire [2:0] queued,
    output wire dispatch, output wire [7:0] dispatch_id, output wire launch,
    output reg completion_valid, input wire completion_ready,
    output reg [7:0] completion_id, output reg [2:0] status,
    output wire [3:0] reserved_pages, output wire [7:0] page_owner,
    input wire dma_valid, output wire dma_ready, input wire [1151:0] dma_words,
    output wire [15:0] source, output wire [15:0] packet_index,
    output wire out_valid, input wire out_ready, output wire [15:0] destination,
    output wire [D*64-1:0] out_data, output wire [D*2-1:0] out_keep,
    output wire [9:0] out_row, output wire [7:0] out_col, output wire out_last,
    output wire issue_fire
);
    localparam PROJ=1, BEGIN_K=2, ACC=3, END_K=4, FENCE=5, CANCEL=6;
    localparam OK=0, ENCODING=1, SHAPE=2, DEPENDENCY=3, COMPUTE=4;
    reg [191:0] fifo [0:3];
    reg [1:0] rd, wr;
    reg [2:0] count;
    reg running, partial, save;
    reg [7:0] owner, live_id;
    reg [9:0] live_m;
    reg [7:0] live_n;
    reg [15:0] src_id, dst_id, progress;
    wire [191:0] head=fifo[rd];
    wire [3:0] opcode=head[3:0];
    wire [7:0] ticket=head[15:8], handle=head[23:16], predecessor=head[31:24];
    wire [9:0] height=head[41:32];
    wire [7:0] width=head[49:42];
    wire [6:0] groups=head[56:50];
    wire [15:0] dst=head[191:176];
    wire continuing=opcode==ACC || opcode==END_K;
    wire keep=opcode==BEGIN_K || opcode==ACC;
    wire calc=opcode>=PROJ && opcode<=END_K;
    wire control=opcode==CANCEL || opcode==FENCE;
    wire malformed=(!calc && !control) || |head[7:5] || |head[63:57] ||
                   (control && (|head[191:32] || head[4])) ||
                   (opcode==FENCE && |head[31:16]) ||
                   ((opcode==PROJ || opcode==BEGIN_K) && predecessor!=0);
    wire bad_shape=calc && (height==0 || width==0 || height>16*D || width>4*D ||
                            groups==0 || groups>64);
    wire owner_ok=partial && handle==owner && predecessor==live_id;
    wire dep_fail=(opcode==CANCEL && !owner_ok) ||
                  (continuing && (!owner_ok || height!=live_m || width!=live_n || dst!=dst_id)) ||
                  ((opcode==PROJ || opcode==BEGIN_K) && partial);
    wire [2:0] reason=malformed ? ENCODING : bad_shape ? SHAPE : dep_fail ? DEPENDENCY : OK;
    assign queued=count;
    assign submit_ready=!rst && count<4;
    wire push=submit_ready && submit_valid;
    assign dispatch=!rst && !running && count!=0 && (!completion_valid || completion_ready);
    assign dispatch_id=ticket;
    assign launch=dispatch && calc && reason==OK;
    wire cancel=dispatch && opcode==CANCEL && reason==OK;
    wire core_ready, core_done, core_error, input_ready;
    wire [3:0] mask=live_m<=4*D ? 4'b0001 : live_m<=8*D ? 4'b0011 :
                    live_m<=12*D ? 4'b0111 : 4'b1111;
    assign reserved_pages=(partial || running) ? mask : 0;
    assign page_owner=owner;
    assign source=src_id;
    assign destination=dst_id;
    assign packet_index=progress;
    assign dma_ready=running && input_ready;
    wire dummy_take, dummy_a, dummy_b, dummy_w;
    replay4_wide #(.D(D),.ROWS(2)) array_core(
        .clk(clk), .rst(rst || cancel), .cmd_valid(launch), .cmd_ready(core_ready),
        .cmd_m(height), .cmd_n(width), .cmd_groups(groups),
        .cmd_resume(continuing), .cmd_more(keep), .cmd_relu(head[4]),
        .cmd_ga(head[95:64]), .cmd_gw(head[127:96]), .cmd_bias(head[159:128]),
        .dma_valid(running && dma_valid), .dma_ready(input_ready), .dma_words(dma_words),
        .out_valid(out_valid), .out_ready(out_ready), .out_data(out_data), .out_keep(out_keep),
        .out_row(out_row), .out_col(out_col), .out_last(out_last),
        .done(core_done), .error(core_error), .issue_fire(issue_fire),
        .take_weights(dummy_take), .write_a(dummy_a), .write_a2(dummy_b), .write_w(dummy_w));

    always @(posedge clk) begin
        if (rst) begin
            rd<=0; wr<=0; count<=0; running<=0; partial<=0; save<=0;
            completion_valid<=0; completion_id<=0; status<=0;
            owner<=0; live_id<=0; live_m<=0; live_n<=0;
            src_id<=0; dst_id<=0; progress<=0;
        end else begin
            if (push) begin fifo[wr]<=instruction; wr<=wr+1'b1; end
            if (dispatch) rd<=rd+1'b1;
            case ({push,dispatch})
                2'b10: count<=count+1'b1;
                2'b01: count<=count-1'b1;
                default: count<=count;
            endcase
            if (completion_valid && completion_ready) completion_valid<=0;
            if (dma_valid && dma_ready) progress<=progress+1'b1;
            if (dispatch) begin
                if (launch && core_ready) begin
                    running<=1; save<=keep; partial<=0; owner<=handle; live_id<=ticket;
                    live_m<=height; live_n<=width;
                    src_id<=head[175:160]; dst_id<=dst; progress<=0;
                end else begin
                    // Encoding, bounds or dependency failures leave a live
                    // continuation intact. A valid CANCEL resets the array.
                    if (cancel) partial<=0;
                    completion_valid<=1; completion_id<=ticket;
                    status<=launch ? COMPUTE : reason;
                end
            end
            if (running && core_done) begin
                running<=0; partial<=save && !core_error;
                completion_valid<=1; completion_id<=live_id;
                status<=core_error ? COMPUTE : OK;
            end
        end
    end
endmodule
`default_nettype wire
