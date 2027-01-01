// SPDX-License-Identifier: Apache-2.0
// R8: one complete pre-normalized, four-head decoder block. Every tensor
// boundary is a physical SRAM transaction. Only active beats and rows are held.
`timescale 1ns/10ps
module m12_transformer #(parameter PARALLEL = 1) (
    input wire clk, reset, overlap,
    input wire in_valid, in_last,
    input wire [31:0] in_data,
    output wire in_ready,
    input wire out_ready,
    output wire out_valid, out_last,
    output wire [31:0] out_data,
    output reg done, fault
);
    localparam N1=0, Q=1, K=2, V=3, SCORE=4, PROB=5, CTX=6, PROJ=7,
               RES1=8, N2=9, U0=10, U1=11, ACT=12, DOWN=13, Y=14, SEND=15;
    localparam READ=0, CAPTURE=1, ISSUE=2, WAITV=3, WBACK=4, UPDATE=5,
               COLLECT=6, MATHIN=7, MATHWAIT=8, MATHWRITE=9, EMIT=10, STOP=11;

    reg [3:0] phase, state;
    reg [4:0] row, term;
    reg [1:0] wb;
    reg [3:0] word_idx;
    reg [31:0] sent_a, sent_b;
    localparam UNITS = PARALLEL ? 8 : 1;
    reg [255:0] rowbuf [0:UNITS-1];
    wire [10:0] committed;
    wire dma_error;
    wire [31:0] req_d, grant_d, grant_a, grant_b, rsp_a, rsp_b, rsp_d;
    wire [8:0] addr_d;
    wire [511:0] data_d;
    wire [1023:0] rd, wr_data;
    wire [31:0] all = 32'hffffffff;
    wire [31:0] row_sel = PARALLEL ? all : 32'hf << {row[2:0],2'b0};
    wire [31:0] soft_sel = PARALLEL ? (32'h11111111 << row[1:0]) : 32'b1 << row;
    wire rms = phase==N1 || phase==N2;
    wire is_soft = phase==PROB;
    wire point = phase==RES1 || phase==ACT || phase==Y;
    wire matrix = phase==Q || phase==K || phase==V || phase==SCORE ||
                  phase==CTX || phase==PROJ || phase==U0 || phase==U1 || phase==DOWN;
    wire [4:0] end_term = phase==DOWN ? 31 :
                           phase==SCORE || phase==CTX ? 3 : 15;
    wire writing = state==WBACK || state==UPDATE || state==MATHWRITE;
    wire [31:0] slice = 32'h11111111 << term[3:2];
    wire [31:0] mask_a = rms ? row_sel : is_soft ? soft_sel :
                         matrix && phase!=SCORE && phase!=CTX && !writing ? slice : all;
    wire [31:0] mask_b = (matrix || phase==RES1 || phase==Y) && !writing ? all : 0;
    wire active;
    wire [31:0] req_a = active ? mask_a & ~sent_a : 0;
    wire [31:0] req_b = active ? mask_b & ~sent_b : 0;
    wire served = active && ((grant_a | sent_a)==mask_a) && ((grant_b | sent_b)==mask_b);
    reg [8:0] src_a, src_b, dst;
    reg [10:0] threshold;
    wire [8:0] addr_a = writing ? dst : src_a;
    wire [8:0] addr_b = src_b;
    wire [1:0] col = term[1:0];
    wire [2:0] wide_col = {term[4],col};
    // Rows per bank. Each input and result stores four consecutive channel
    // pairs. V is written directly in transposed order for the context dot.
    always @* begin
        src_a=0; src_b=0; dst=0; threshold=64;
        case(phase)
            N1: begin src_a=col; dst=4+wb; end
            Q:  begin src_a=4+col; src_b=128+term; dst=8+wb; end
            K:  begin src_a=4+col; src_b=144+term; dst=12+wb; end
            V:  begin src_a=4+col; src_b=160+term; dst=16+wb; end
            SCORE: begin src_a=8+col; src_b=12+col; dst=20+wb; end
            PROB: begin src_a=20+col; dst=24+wb; end
            CTX: begin src_a=24+col; src_b=16+col; dst=28+wb; end
            PROJ: begin src_a=28+col; src_b=176+term; dst=32+wb; end
            RES1: begin src_a=col; src_b=32+col; dst=36+col; end
            N2: begin src_a=36+col; dst=40+wb; end
            U0: begin src_a=40+col; src_b=192+term; dst=44+wb; end
            U1: begin src_a=40+col; src_b=208+term; dst=48+wb; end
            ACT: begin src_a=44+term; dst=52+term; end
            DOWN: begin src_a=52+wide_col; src_b=224+term; dst=60+wb; end
            Y: begin src_a=36+col; src_b=60+col; dst=64+col; end
            SEND: src_a=64+col;
            default: src_a=0;
        endcase
        if(!overlap) threshold=1088;
        else if(src_b>=128) threshold=72+{src_b[6:0],3'b0};
    end
    wire halt = reset || fault || dma_error;
    assign active = !halt && (writing || (state==READ && committed>=threshold));
    wire ready_dma;
    assign in_ready=ready_dma && !halt;
    m12_dma load(
        .clk(clk), .reset(reset || fault), .in_valid(in_valid && !halt),
        .in_last(in_last), .in_data(in_data), .in_ready(ready_dma),
        .pending(req_d), .addr(addr_d), .data(data_d), .grant(grant_d),
        .committed(committed), .error(dma_error));

    wire [4095:0] operand_a, operand_b;
    wire [8191:0] results;
    wire beat_ready, vector_valid, vector_error;
    wire take_vector = state==WBACK && wb==3 && served;
    m12_array engine(
        .clk(clk), .reset(halt), .in_valid(state==ISSUE && !halt), .in_ready(beat_ready),
        .in_first(term==0), .in_last(term==end_term), .in_a(operand_a), .in_b(operand_b),
        .out_valid(vector_valid), .out_ready(take_vector), .out_data(results),
        .out_fault(vector_error));

    wire [UNITS-1:0] unit_ready, unit_valid;
    wire math_ready = &unit_ready;
    wire math_valid = &unit_valid;
    wire [255:0] math_data [0:UNITS-1];

    function automatic [7:0] point_byte(input signed [7:0] a, b, input relu);
        reg signed [8:0] sum;
        begin
            sum = a+b;
            if(relu) point_byte=a[7] ? 0 : a;
            else if(sum>127) point_byte=8'd127;
            else if(sum< -127) point_byte=8'h81;
            else point_byte=sum[7:0];
        end
    endfunction

    reg [31:0] left [0:31];
    reg [15:0] right [0:31];
    wire [511:0] output_slice;
    wire [15:0] math_pairs [0:4*UNITS-1];
    genvar i,k,g;
    generate for(g=0;g<UNITS;g=g+1) begin: side_rows
        localparam [2:0] TOKEN=g;
        wire [2:0] query = PARALLEL ? TOKEN : row[4:2];
        wire [4:0] source = PARALLEL ? {TOKEN,row[1:0]} : row;
        m12_math side(
            .clk(clk), .reset(halt), .in_valid(state==MATHIN && !halt && math_ready),
            .in_ready(unit_ready[g]), .is_soft(is_soft), .query(query), .row_data(rowbuf[g]),
            .out_valid(unit_valid[g]), .out_ready(state==MATHWRITE && wb==3 && served),
            .out_data(math_data[g]));
        integer z;
        always @(posedge clk) begin
            if(reset) rowbuf[g]<=0;
            else if(state==COLLECT) begin
                if(is_soft) rowbuf[g]<={128'b0,left[source],rowbuf[g][127:32]};
                else for(z=0;z<4;z=z+1)
                    rowbuf[g][64*z+:64]<={left[4*(PARALLEL ? g : row[2:0])+z][15:0],
                                          rowbuf[g][64*z+16+:48]};
            end
        end
        for(k=0;k<4;k=k+1) begin: extract
            wire [63:0] group = math_data[g][64*k+:64];
            assign math_pairs[g*4+k] = group[16*wb+:16];
        end
    end endgenerate

    generate for(i=0;i<32;i=i+1) begin: banks
        wire [2:0] grant, owner;
        wire [31:0] dout;
        m12_bank mem(
            .clk(clk), .reset(halt),
            .req_valid({req_d[i],req_b[i],req_a[i]}),
            .req_write({1'b1,1'b0,writing}), .req_addr({addr_d,addr_b,addr_a}),
            .req_wdata({16'b0,data_d[16*i+:16],32'b0,wr_data[32*i+:32]}),
            .req_ready(grant), .rsp_valid(owner), .rsp_data(dout));
        assign {grant_d[i],grant_b[i],grant_a[i]}=grant;
        assign {rsp_d[i],rsp_b[i],rsp_a[i]}=owner;
        assign rd[32*i+:32]=dout;
        // The last response to a read is sampled in CAPTURE, before ISSUE.
        always @(posedge clk) begin
            if(rsp_a[i] && (state==CAPTURE || (state==READ && sent_a[i]))) left[i]<=dout;
            if(rsp_b[i]) right[i]<=dout[15:0];
        end
        assign output_slice[16*i+:16]=left[i][15:0];
        wire [15:0] a_lin = left[(i/4)*4+term[3:2]][15:0];
        wire [15:0] a_vec = (phase==SCORE || phase==CTX) ? left[i][15:0] : a_lin;
        for(k=0;k<8;k=k+1) begin: distribute
            assign operand_a[16*(8*i+k)+:16]=a_vec;
            assign operand_b[16*(8*i+k)+:16]=phase==SCORE ?
                right[4*k+(i%4)] : right[8*(i%4)+k];
        end
        wire [63:0] normal, transposed;
        wire [255:0] group=results[256*i+:256];
        assign normal=group[64*wb+:64];
        for(k=0;k<2;k=k+1) begin: transpose
            wire [127:0] words;
            assign words={results[32*(192+32*k+i)+:32],results[32*(128+32*k+i)+:32],
                          results[32*(64+32*k+i)+:32],results[32*(32*k+i)+:32]};
            assign transposed[32*k+:32]=words[32*wb+:32];
        end
        wire [63:0] accum=phase==V ? transposed : normal;
        wire [31:0] quant;
        wire [15:0] updated;
        for(k=0;k<2;k=k+1) begin: scale
            m12_quant q(
                .acc(accum[32*k+:32]), .score(phase==SCORE), .context_op(phase==CTX),
                .by32(phase==PROJ || phase==DOWN), .value(quant[16*k+:16]));
            assign updated[8*k+:8]=point_byte(left[i][8*k+:8],right[i][8*k+:8],phase==ACT);
        end
        localparam integer BASE = PARALLEL ? 4*(i/4) : 0;
        wire [15:0] math_write = is_soft ? math_pairs[BASE] : math_pairs[BASE+i%4];
        assign wr_data[32*i+:32]=state==MATHWRITE ? {16'b0,math_write} :
                                state==UPDATE ? {16'b0,updated} :
                                phase==SCORE ? quant : {16'b0,quant[23:16],quant[7:0]};
    end endgenerate

    assign out_valid=state==EMIT && !halt;
    assign out_data=output_slice[32*word_idx+:32];
    assign out_last=out_valid && word_idx==15 && term==3;
    always @(posedge clk) begin
        if(reset) begin
            phase<=N1; state<=READ; term<=0; row<=0; wb<=0; word_idx<=0;
            done<=0; fault<=0; sent_a<=0; sent_b<=0;
        end else if(fault || dma_error || vector_error) begin
            state<=STOP; fault<=1; done<=0;
        end else begin
            if(active) begin
                sent_a<=served ? 0 : (sent_a|grant_a);
                sent_b<=served ? 0 : (sent_b|grant_b);
            end
            case(state)
                READ: if(served) state<=CAPTURE;
                CAPTURE: begin
                    if(matrix) state<=ISSUE;
                    else if(point) state<=UPDATE;
                    else if(phase==SEND) state<=EMIT;
                    else state<=COLLECT;
                end
                ISSUE: if(beat_ready) begin
                    if(term==end_term) state<=WAITV;
                    else begin term<=term+1'b1; state<=READ; end
                end
                WAITV: if(vector_valid) state<=WBACK;
                WBACK: if(served) begin
                    wb<=wb+1'b1;
                    if(wb==3) begin phase<=phase+1'b1; term<=0; state<=READ; end
                end
                UPDATE: if(served) begin
                    state<=READ;
                    if(term==(phase==ACT ? 7 : 3)) begin term<=0; phase<=phase+1'b1; end
                    else term<=term+1'b1;
                end
                COLLECT: begin
                    if(term==3) begin term<=0; state<=MATHIN; end
                    else begin term<=term+1'b1; state<=READ; end
                end
                MATHIN: if(math_ready) state<=MATHWAIT;
                MATHWAIT: if(math_valid) state<=MATHWRITE;
                MATHWRITE: if(served) begin
                    wb<=wb+1'b1;
                    if(wb==3) begin
                        state<=READ;
                        if(row==(PARALLEL ? (is_soft ? 3 : 0) : (is_soft ? 31 : 7))) begin row<=0; phase<=phase+1'b1; end
                        else row<=row+1'b1;
                    end
                end
                EMIT: if(out_ready) begin
                    word_idx<=word_idx+1'b1;
                    if(word_idx==15) begin
                        if(term==3) begin done<=1; state<=STOP; end
                        else begin term<=term+1'b1; state<=READ; end
                    end
                end
                STOP: state<=STOP;
                default: begin state<=STOP; fault<=1; end
            endcase
        end
    end
endmodule
