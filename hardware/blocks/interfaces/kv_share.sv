`timescale 1ns/1ps
`default_nettype none
// Atomic group of H attention heads. A 16-position group is exactly 51 beats.
// The producer pads the last group with valid encodings of zero. Only the
// unpadded prefix is enabled. No outstanding read can change context identity.
module kv_share #(parameter integer H=4) (
  input wire clk, rst,
  input wire cfg_valid, output wire cfg_ready,
  input wire [15:0] cfg_id, input wire [10:0] cfg_count,
  input wire [H*2048-1:0] cfg_queries,
  input wire dma_valid, output wire dma_ready, input wire [511:0] dma_data,
  input wire dma_last,
  output wire valid, input wire ready,
  output wire [H*2048-1:0] result,
  output wire [H*55-1:0] denominators,
  output wire [H*7-1:0] flags,
  output reg [15:0] result_id, output reg frame_fault
);
  reg busy;
  reg [10:0] count;
  reg [6:0] written, emitted;
  reg [5:0] beat;
  reg [3:0] member;
  reg [1:0] full;
  reg [26111:0] bank0, bank1;
  wire [10:0] total_minus_one = count-11'd1;
  wire [10:0] cfg_minus_one=cfg_count-11'd1;
  wire [6:0] groups={1'b0,total_minus_one[9:4]}+7'd1;
  wire [H-1:0] config_free,can_feed,reply;
  wire legal=cfg_count>=1 && cfg_count<=1024;
  assign cfg_ready=!rst && !busy && !frame_fault && (&config_free);
  wire start=cfg_ready && cfg_valid && legal;
  wire [10:0] pos={emitted,member};
  wire [14:0] base_bit=member * 15'd1632;
  wire [1631:0] pair_bits=emitted[0] ? bank1[base_bit+:1632] : bank0[base_bit+:1632];
  wire feed=!rst && !frame_fault && busy && full[emitted[0]] && (&can_feed);
  wire last_item=(emitted+1==groups) && (&member);
  wire last_word=(written+1==groups) && beat==50;
  assign dma_ready=!rst && !frame_fault && busy && written<groups && !full[written[0]];
  assign valid=!rst && !frame_fault && busy && (&reply);
  always @(posedge clk) begin
    if(rst) begin
      busy<=0; full<=0; frame_fault<=0; count<=0; written<=0; emitted<=0;
      member<=0; beat<=0; result_id<=0;
    end else if(!frame_fault) begin
      if(cfg_valid && cfg_ready && !legal) frame_fault<=1;
      if(start) begin
        busy<=1; full<=0; count<=cfg_count; written<=0; emitted<=0;
        member<=0; beat<=0; result_id<=cfg_id;
      end
      if(dma_valid && dma_ready) begin
        if(dma_last!=last_word)frame_fault<=1;
        if(written[0])bank1[beat*512+:512]<=dma_data;
        else bank0[beat*512+:512]<=dma_data;
        if(beat==50) begin
          full[written[0]]<=1; written<=written+1'b1; beat<=0;
        end else beat<=beat+1'b1;
      end
      if(feed) begin
        if(&member) begin
          full[emitted[0]]<=0; emitted<=emitted+1'b1;
        end
        member<=member+1'b1;
      end
      if(valid && ready)busy<=0;
    end
  end
  genvar h;
  generate for(h=0;h<H;h=h+1)begin: lane
    head128 unit(
      .clk(clk),.rst(rst),.cfg_valid(start),.cfg_ready(config_free[h]),
      .cfg_last_group(cfg_minus_one[9:4]),.cfg_causal(1'b1),.cfg_query(cfg_minus_one[9:0]),
      .cfg_coarse(1'b0),.cfg_wide(1'b0),.cfg_auto(1'b1),.cfg_extend(1'b1),
      .cfg_q_bf16(cfg_queries[h*2048+:2048]),
      .in_valid(feed),.in_ready(can_feed[h]),.in_k(pair_bits[815:0]),.in_v(pair_bits[1631:816]),
      .in_keep(pos<count),.in_last(last_item),.out_valid(reply[h]),.out_ready(valid && ready),
      .out_values(result[h*2048+:2048]),.out_denominator(denominators[h*55+:55]),
      .out_error(flags[h*7]),.out_empty(flags[h*7+1]),.clipped_score(flags[h*7+2]),
      .clipped_value(flags[h*7+3]),.out_score_wide(flags[h*7+4]),
      .out_value_wide(flags[h*7+5]),.out_value_extra(flags[h*7+6]));
  end endgenerate
endmodule
`default_nettype wire
