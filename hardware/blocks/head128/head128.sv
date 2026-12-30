`timescale 1ns/1ps
`default_nettype none
// A single query, 16..1024 positions (mask unused positions), 128 dimensions.
// Key and value are independent 102-byte KV128 records. Four decoder lanes
// serve both passes. Array reads are logical ports, not a physical SRAM claim.
module head128 (
 input wire clk, rst,
 input wire cfg_valid, output wire cfg_ready,
 input wire [5:0] cfg_last_group, input wire cfg_causal,
 input wire [9:0] cfg_query, input wire cfg_coarse, cfg_wide, cfg_auto, cfg_extend,
 input wire [2047:0] cfg_q_bf16,
 input wire in_valid, output wire in_ready,
 input wire [815:0] in_k, in_v,
 input wire in_keep, in_last,
 output wire out_valid, input wire out_ready,
 output wire [2047:0] out_values,
 output reg [54:0] out_denominator,
 output reg out_error, out_empty, clipped_score, clipped_value,
 output reg out_score_wide, out_value_wide, out_value_extra
);
 localparam [3:0] IDLE=0,LOAD=1,DOTS=2,TAIL=3,BEGIN_SM=4,POOL=5,FLUSH=6,PREP=7,DIVIDE=8,HOLD=9;
 reg [3:0] state;
 reg [5:0] g,last_group;
 reg [3:0] lane;
 reg [4:0] word_idx;
 reg [2047:0] q;
 reg causal,coarse,adaptive,extend_values;
 reg [9:0] query;
 reg [815:0] kbank [0:15];
 reg [815:0] vbank [0:1023];
 reg [255:0] scores [0:63];
 reg [255:0] broad_scores [0:63];
 reg [15:0] masks [0:63];
 reg [31:0] partial [0:15];
 assign cfg_ready=!rst && state==IDLE;
 assign in_ready=!rst && state==LOAD;
 assign out_valid=!rst && state==HOLD;
 wire start=cfg_ready && cfg_valid;
 wire end_key=(&lane) && (&word_idx);
 wire end_group=(g==last_group);
 wire [9:0] position={g,lane};

 function automatic bad_scale(input [15:0] x);
    bad_scale=x[15] || (x==0) || (&x[14:10]);
 endfunction
 function automatic bad_frame(input [815:0] x);
    bad_frame=bad_scale(x[15:0]) || bad_scale(x[319:304]) || bad_scale(x[623:608]);
 endfunction
 function automatic [15:0] bf(input [31:0] x);
    bf=x[31:16]+(x[15] && (|x[14:0] || x[16]));
 endfunction
 // {saturation, signed result}. Scale by 181/8 for scores (frac=8),
 // by 4096 for V or by 16 and then align coarse V to 12 fractional bits.
 // Wide mode uses Q13.3 scores and Q7.9 values (sign included).
 // Optional third V range Q10.6 covers peaks in late layers.
 function automatic [16:0] quant(input [31:0] x,input is_score,input low,input broader,input extra);
    reg [31:0] magnitude,retained,limit,bias;
    reg [15:0] result;
    reg overflow;
    integer shift;
    begin
       magnitude={8'b0,1'b1,x[22:0]}*(is_score ? 32'd181:32'd1);
       shift=(is_score ? (broader ? 158:153) : (low ? 146 : (extra ? 144 : (broader ? 141:138))))-x[30:23];
       if(x[30:23]==0 || shift>32) retained=0;
       else if(shift<=0)retained=32'hffffffff;
       else begin
          retained=(shift==32)?0:magnitude>>shift;
          bias=32'b1<<(shift-1);
          // The scaled mantissa is < 2^32. Handle the middle point explicitly.
          if ((magnitude & bias)!=0 && ((magnitude & (bias-1))!=0 || retained[0]))
             retained=retained+1;
       end
       limit=(low ? 32'd127:32'd32767)+x[31];
       overflow=(retained>limit);
       if(overflow)retained=limit;
       result=x[31] ? -retained[15:0]:retained[15:0];
       if(low)result=result<<8;
       quant={overflow,result};
    end
 endfunction
 wire [127:0] q_invalid;
 for(genvar u=0;u<128;u=u+1)begin: check_query
    assign q_invalid[u]=&cfg_q_bf16[16*u+7+:8];
 end
 // The two score passes are supplied entirely from local storage.
 wire sm_config,sm_in_ready,sm_replay,sm_valid,sm_empty,sm_last,sm_error;
 wire [495:0] weights;
 wire [54:0] weight_sum;
 reg [5:0] sidx;
 reg feeding;
 wire use_value=(state==POOL && sm_valid);
 wire sm_pop=use_value && end_key;
 softmax16 sm(
   .clk(clk),.rst(rst),.cfg_valid(state==BEGIN_SM),.cfg_ready(sm_config),
   .cfg_frac(out_score_wide?4'd3:4'd8),.cfg_causal(causal),.cfg_query({14'b0,query}),
   .in_valid(feeding),.in_ready(sm_in_ready),.replay(sm_replay),
   .in_scores(out_score_wide ? broad_scores[sidx] : scores[sidx]),.in_keep(masks[sidx]),.in_last(sidx==last_group),
   .out_valid(sm_valid),.out_ready(sm_pop),.out_weights(weights),.out_keep(),
   .out_sum(weight_sum),.out_max(),.out_empty(sm_empty),.out_last(sm_last),.out_error(sm_error)
 );
 // Exact INT6 x binary16 decoding. One pack of four values each cycle.
 wire use_key=state==DOTS;
 wire [815:0] current=use_key ? kbank[lane]:use_value ? vbank[position]:816'b0;
 wire [15:0] scale=(word_idx<12)?current[15:0]:(word_idx<24)?current[319:304]:current[623:608];
 wire [9:0] offset=word_idx*24+((word_idx<12)?16:(word_idx<24)?32:48);
 wire [23:0] codes=current[offset+:24];
 wire [31:0] unpack [0:3];
 wire [63:0] keys;
 wire [16:0] values [0:3];
 reg [1:0] k_pipe,v_pipe,v_last,v_first,v_enabled;
 reg [8:0] index1,index2;
 reg [30:0] weight1,weight2;
 wire [3:0] target_key=index2[3:0];
 wire [4:0] target_word=index2[8:4];
 wire [63:0] qword=q[64*target_word+:64];
 for(genvar a=0;a<4;a=a+1)begin: unpack_four
    kv_lane decoder(.clk(clk),.advance(1'b1),.code(codes[6*a+:6]),.scale(scale),.value(unpack[a]));
    assign keys[16*a+:16]=bf(unpack[a]);
    assign values[a]=quant(unpack[a],1'b0,coarse,out_value_wide,out_value_extra);
 end
 // 16 interleaved keys. The adder loop returns after 15 clocks.
 wire bf_valid;
 wire [31:0] total;
 reg [8:0] tags [0:14];
 wire [8:0] retire=tags[14];
 wire [16:0] scaled=quant(total,1'b1,1'b0,1'b0,1'b0);
 wire [16:0] scaled_broad=quant(total,1'b1,1'b0,1'b1,1'b0);
 wire score_active=masks[g][retire[3:0]] && (!causal || {g,retire[3:0]}<=query);
 // |code| <= 32. For valid positive FP16 scales <= 1/4, -8 is
 // representable and the positive side is <= 31/4. Ignore masked positions.
 wire value_risk=(in_v[15:0]>16'h3400 || in_v[319:304]>16'h3400 || in_v[623:608]>16'h3400);
 // The same proof gives -64..+62 at scale 2. Positive FP16 words are monotone.
 wire value_high=(in_v[15:0]>16'h4000 || in_v[319:304]>16'h4000 || in_v[623:608]>16'h4000);
 wire final_score=bf_valid && (&retire);
 att_pe #(.LANES(4)) pe(.clk(clk),.rst(rst),.issue(k_pipe[1]),.fp4(1'b0),
    .a(k_pipe[1]?qword:64'b0),.b(k_pipe[1]?keys:64'b0),
    .acc((k_pipe[1] && target_word!=0)?partial[target_key]:32'b0),
    .fp4_valid(),.dot_q4(),.bf_valid(bf_valid),.y(total));

 // A four-way weighted sum in signed fixed point. Each component is
 // updated only every 32 clocks. The common denominator is computed by sm.
 wire [2047:0] answer;
 assign out_values=(out_error || out_empty)?2048'b0:answer;
 reg [4:0] batch;
 reg [3:0] iteration;
 reg [69:0] shifted;
 reg [69:0] remainder [0:3];
 reg [15:0] quotient [0:3];
 reg [3:0] negative;
 wire [3:0] clipped_v;
 for(genvar m=0;m<4;m=m+1)begin: column
    wire signed [15:0] vv=values[m][15:0];
    wire signed [31:0] ww={1'b0,weight2};
    wire signed [47:0] prod=ww*vv;
    reg signed [62:0] numerator [0:31];
    reg [15:0] result [0:31];
    for(genvar t=0;t<32;t=t+1)begin: route
       assign answer[64*t+16*m+:16]=result[t];
    end
    wire signed [62:0] new_value=(v_first[1]?63'b0:numerator[target_word])+{{15{prod[47]}},prod};
    wire [62:0] absolute=numerator[batch][62] ? -numerator[batch]:numerator[batch];
    wire ge=remainder[m]>=shifted;
    wire [69:0] sub=ge ? remainder[m]-shifted:remainder[m];
    wire [15:0] cand={quotient[m][14:0],ge};
    wire [70:0] twice={sub,1'b0};
    wire [70:0] den={16'b0,out_denominator};
    wire [15:0] rounded=cand+(twice>den || (twice==den && cand[0]));
    assign clipped_v[m]=values[m][16];
    always @(posedge clk)begin
       if(v_pipe[1])numerator[target_word]<=new_value;
       if(state==PREP)begin
          negative[m]<=numerator[batch][62];
          remainder[m]<={7'b0,absolute}; quotient[m]<=0;
       end else if(state==DIVIDE)begin
          remainder[m]<=sub;quotient[m]<=cand;
          if(&iteration)result[batch]<=negative[m] ? -rounded:rounded;
       end
    end
 end

 integer i;
 always @(posedge clk)begin
    if(rst)begin
       state<=IDLE;g<=0;lane<=0;word_idx<=0;
       k_pipe<=0;v_pipe<=0;v_first<=0;v_last<=0;v_enabled<=0;
       out_score_wide<=0;out_value_wide<=0;out_value_extra<=0;extend_values<=0;
       feeding<=0;sidx<=0;batch<=0;
       out_denominator<=0;out_empty<=0;out_error<=0;
       clipped_value<=0;clipped_score<=0;
    end else begin
       k_pipe<={k_pipe[0],use_key};
       v_pipe<={v_pipe[0],use_value};
       v_first<={v_first[0],position==0};
       v_enabled<={v_enabled[0],masks[g][lane] && (!causal || position<=query)};
       v_last<={v_last[0],sm_pop && end_group};
       index1<={word_idx,lane};index2<=index1;
       weight1<=weights[lane*31+:31];weight2<=weight1;
       tags[0]<=index2;
       for(i=1;i<15;i=i+1)tags[i]<=tags[i-1];
       if(bf_valid)begin
           partial[retire[3:0]]<=total;
           if(&total[30:23])out_error<=1;
           if(&retire[8:4])begin
              scores[g][16*retire[3:0]+:16]<=scaled[15:0];
              broad_scores[g][16*retire[3:0]+:16]<=scaled_broad[15:0];
              if(score_active)begin
                 if(adaptive && scaled[16])out_score_wide<=1;
                 if((adaptive || out_score_wide) ? scaled_broad[16] : scaled[16])clipped_score<=1;
              end
           end
       end
       if(v_pipe[1] && v_enabled[1] && (|clipped_v))clipped_value<=1;
       if(feeding && sm_in_ready)begin
           if(sidx==last_group)begin
              sidx<=0;
              if(sm_replay)feeding<=0;
           end else sidx<=sidx+1'b1;
       end
       case(state)
         IDLE:if(start)begin
            state<=LOAD;g<=0;lane<=0;word_idx<=0;
            q<=cfg_q_bf16;causal<=cfg_causal;query<=cfg_query;coarse<=cfg_coarse;adaptive<=cfg_auto;
            out_score_wide<=cfg_wide;out_value_wide<=cfg_wide;out_value_extra<=0;
            extend_values<=cfg_extend;
            last_group<=cfg_last_group;
            out_error<=(|q_invalid) || (cfg_extend && !cfg_auto) || (cfg_coarse && cfg_wide) || (cfg_auto && (cfg_coarse || cfg_wide));out_empty<=0;out_denominator<=0;
            clipped_value<=0;clipped_score<=0;
         end
         LOAD:if(in_valid && in_ready)begin
            kbank[lane]<=in_k;vbank[position]<=in_v;
            masks[g][lane]<=in_keep;
            if(adaptive && in_keep && (!causal || position<=query))begin
               if(value_risk)out_value_wide<=1;
               if(extend_values && value_high)out_value_extra<=1;
            end
            if(bad_frame(in_k) || bad_frame(in_v) || (in_last!=(( &lane) && end_group)))
               out_error<=1;
            lane<=lane+1'b1;
            if(&lane)begin state<=DOTS;word_idx<=0;end
         end
         DOTS:begin
            lane<=lane+1'b1;
            if(&lane)word_idx<=word_idx+1'b1;
            if(end_key)state<=TAIL;
         end
         TAIL:if(final_score)begin
            if(end_group)begin state<=BEGIN_SM;g<=0;end
            else begin state<=LOAD;g<=g+1'b1;end
         end
         BEGIN_SM:if(sm_config)begin
            state<=POOL;g<=0;lane<=0;word_idx<=0;sidx<=0;feeding<=1;
         end
         POOL:if(use_value)begin
            word_idx<=word_idx+1'b1;
            if(&word_idx)lane<=lane+1'b1;
            if(end_key)begin
               if(sm_error || sm_last!=end_group)out_error<=1;
               if(end_group)begin
                  state<=FLUSH;
                  out_denominator<=weight_sum;out_empty<=sm_empty;
                  if(weight_sum==0 && !sm_empty)out_error<=1;
               end else g<=g+1'b1;
            end
         end
         FLUSH:if(v_last[1])begin state<=PREP;batch<=0;end
         PREP:begin
            iteration<=0;shifted<={out_denominator,15'b0};
            state<=DIVIDE;
         end
         DIVIDE:begin
            iteration<=iteration+1'b1;shifted<=shifted>>1;
            if(&iteration)begin
               batch<=batch+1'b1;
               if(&batch)state<=HOLD;
               else state<=PREP;
            end
         end
         HOLD:if(out_ready)state<=IDLE;
         default:begin state<=IDLE;out_error<=1;end
       endcase
    end
 end
endmodule
`default_nettype wire
