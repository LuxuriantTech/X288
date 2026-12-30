`timescale 1ns/1ps
`default_nettype none
// Fixed geometry for a coherent group of projections. Only issue a complete
// descriptor after its last packet is stored. One physical W slice per slot.
module bridge #(parameter D=2, parameter LANES=2, parameter M=16*D, parameter N=4*D,
                parameter CAP=64)(
    input wire clk, rst,
    input wire load_valid, output wire load_ready, input wire [191:0] instruction,
    input wire [LANES*1152-1:0] load_a, input wire [575:0] load_w,
    input wire allow_read, output wire read_ready, output wire read_fire,
    output wire [1:0] occupied, output wire commit, output wire release_bank,
    output wire [15:0] packet_index, source,
    output wire launch, issue, output wire [7:0] dispatch_id,
    output wire complete, input wire ack, output wire [7:0] ticket,
    output wire [LANES-1:0] out_valid, input wire [LANES-1:0] out_ready,
    output wire [LANES*D*64-1:0] out_data, output wire [LANES*D*2-1:0] out_keep,
    output wire [LANES*10-1:0] out_row, output wire [LANES*8-1:0] out_col,
    output wire [LANES-1:0] out_last, output wire fault
);
    localparam A=(M+7)/8, W=(N+7)/8, BEATS=(A+W+1)/2;
    // Contract: M >= N, constant across the chain, 1..CAP groups per segment.
    // The two consecutive A accesses can be banked by half-line parity.
    reg [LANES*576-1:0] activations [0:2*CAP*A-1];
    reg [575:0] weights [0:2*CAP*W-1];
    reg [6:0] groups [0:1];
    reg [15:0] label_id [0:1];
    reg [1:0] full;
    reg wr,rd;
    reg [5:0] wb,rb,wg,rg;
    reg [191:0] saved_cmd;
    wire [191:0] cmd=(wb==0 && wg==0) ? instruction : saved_cmd;
    wire [6:0] size=cmd[56:50];
    wire final_in=wb==BEATS-1 && wg+7'd1==size;
    wire final_read=rb==BEATS-1 && rg+7'd1==groups[rd];
    wire [LANES-1:0] can_submit, can_read, returned, started, issued;
    wire [LANES*8-1:0] ids, tickets;
    wire [LANES*16-1:0] sources, positions;
    wire [LANES-1:0] errors;
    assign load_ready=!rst && !full[wr] && (!final_in || &can_submit);
    wire write_packet=load_valid && load_ready;
    assign commit=write_packet && final_in;
    assign read_ready=!rst && full[rd] && &can_read;
    assign read_fire=read_ready && allow_read;
    assign release_bank=read_fire && final_read;
    assign occupied=full;
    wire [15:0] wa=wb<W ? wb : 2*wb-W;
    wire [15:0] ra=rb<W ? rb : 2*rb-W;
    wire [15:0] wa_addr=(wr*CAP+wg)*A+wa;
    wire [15:0] ra_addr=(rd*CAP+rg)*A+ra;
    wire [15:0] ww_addr=(wr*CAP+wg)*W+wb;
    wire [15:0] rw_addr=(rd*CAP+rg)*W+rb;
    wire [LANES*576-1:0] first_a=activations[ra_addr];
    wire [LANES*576-1:0] second_a=(ra+1<A) ? activations[ra_addr+1] : {LANES*576{1'b1}};
    wire [575:0] shared_w=rb<W ? weights[rw_addr] : 576'b0;

    always @(posedge clk) begin
        if (rst) begin
            full<=0; wr<=0; rd<=0; wb<=0; rb<=0; wg<=0; rg<=0; saved_cmd<=0;
        end else begin
            if (write_packet) begin
                if (wb==0 && wg==0) saved_cmd<=instruction;
                activations[wa_addr]<=load_a[LANES*576-1:0];
                if (wb<W) weights[ww_addr]<=load_w;
                else if (wa+1<A) activations[wa_addr+1]<=load_a[LANES*1152-1:LANES*576];
                if (commit) begin
                    full[wr]<=1; groups[wr]<=size; label_id[wr]<=cmd[175:160];
                    wb<=0; wg<=0; wr<=!wr;
                end else if (wb==BEATS-1) begin wb<=0; wg<=wg+1'b1; end
                else wb<=wb+1'b1;
            end
            if (read_fire) begin
                if (release_bank) begin full[rd]<=0; rd<=!rd; rb<=0; rg<=0; end
                else if (rb==BEATS-1) begin rb<=0; rg<=rg+1'b1; end
                else rb<=rb+1'b1;
            end
        end
    end
    assign complete=&returned;
    assign launch=started[0];
    assign issue=issued[0];
    assign ticket=tickets[7:0];
    assign dispatch_id=ids[7:0];
    assign source=sources[15:0];
    assign packet_index=positions[15:0];
    assign fault=|errors || (|started != &started) || (|issued != &issued) ||
                 (read_fire && (source!=label_id[rd] || packet_index!=rg*BEATS+rb)) ||
                 (write_packet && (cmd[41:32]!=M || cmd[49:42]!=N || size==0 || size>CAP));
    genvar i;
    generate for(i=0;i<LANES;i=i+1) begin: engines
        wire [575:0] upper=rb<W ? shared_w : second_a[i*576+:576];
        wire [2:0] code;
        wire [3:0] locked;
        wire [7:0] owner;
        wire [15:0] target;
        assign errors[i]=(returned[i] && code!=0) || (complete && tickets[i*8+:8]!=ticket) ||
                       (read_fire && (positions[i*16+:16]!=packet_index || sources[i*16+:16]!=source)) ||
                       (out_valid[i] && target!=16'd47) ||
                       (started[i] && ids[i*8+:8]!=dispatch_id);
        replay_front_wide #(.D(D)) engine(
            .clk(clk), .rst(rst), .submit_valid(commit), .submit_ready(can_submit[i]),
            .instruction(cmd), .queued(), .dispatch(), .dispatch_id(ids[i*8+:8]), .launch(started[i]),
            .completion_valid(returned[i]), .completion_ready(ack && complete),
            .completion_id(tickets[i*8+:8]), .status(code),
            .reserved_pages(locked), .page_owner(owner),
            .dma_valid(read_fire), .dma_ready(can_read[i]),
            .dma_words({upper,first_a[i*576+:576]}),
            .source(sources[i*16+:16]), .packet_index(positions[i*16+:16]),
            .out_valid(out_valid[i]), .out_ready(out_ready[i]), .destination(target),
            .out_data(out_data[i*D*64+:D*64]), .out_keep(out_keep[i*D*2+:D*2]),
            .out_row(out_row[i*10+:10]), .out_col(out_col[i*8+:8]),
            .out_last(out_last[i]), .issue_fire(issued[i]));
    end endgenerate
endmodule
`default_nettype wire
