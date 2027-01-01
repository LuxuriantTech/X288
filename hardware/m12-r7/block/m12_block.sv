// SPDX-License-Identifier: Apache-2.0
// R7 research datapath. Every matrix product runs on 256 unmodified R5 cores.
// Tensor storage is a behavioral register file. It is not a physical SRAM model.
`timescale 1ns/10ps
module m12_block (
    input wire clk, reset,
    // These configuration inputs stay fixed until the next reset.
    input wire compact, overlap, stream_down, paired,
    input wire in_valid,
    output wire in_ready,
    input wire [31:0] in_data,
    input wire in_last,
    output wire out_valid,
    input wire out_ready,
    output wire [31:0] out_data,
    output wire out_last,
    output reg done,
    output wire fault
);
    localparam N1=0, Q=1, K=2, V=3, SCORE=4, PROB=5, CTX=6, PROJ=7,
               RES1=8, N2=9, U0=10, U1=11, ACT=12, DOWN=13, Y=14, SEND=15, STOP=16, NEXT=17;

    wire r8, r4, write8, write4, done8, done4, err8, err4;
    wire [11:0] addr8, addr4;
    wire [31:0] data8, data4;
    m12_loader #(.WORDS(2112)) bytes_in (
        .clk(clk), .reset(reset || compact), .in_valid(in_valid && !compact),
        .in_ready(r8), .in_data(in_data), .in_last(in_last), .wr_valid(write8),
        .wr_ready(1'b1), .wr_addr(addr8), .wr_data(data8), .done(done8), .fault(err8));
    m12_loader #(.WORDS(1088)) nibbles_in (
        .clk(clk), .reset(reset || !compact), .in_valid(in_valid && compact),
        .in_ready(r4), .in_data(in_data), .in_last(in_last), .wr_valid(write4),
        .wr_ready(1'b1), .wr_addr(addr4), .wr_data(data4), .done(done4), .fault(err4));
    wire wr = compact ? write4 : write8;
    wire [11:0] addr = compact ? addr4 : addr8;
    wire [31:0] data = compact ? data4 : data8;
    wire loaded = compact ? done4 : done8;
    wire next_ready, next_wr, next_loaded, next_fault;
    wire [11:0] next_addr;
    wire [31:0] next_data;
    // In paired mode a separate 256-byte activation bank may prefetch the
    // next independent input while this block drains. The weights never change.
    m12_loader #(.WORDS(64)) lookahead (
        .clk(clk), .reset(reset || !paired), .in_valid(in_valid && loaded && paired),
        .in_ready(next_ready), .in_data(in_data), .in_last(in_last), .wr_valid(next_wr),
        .wr_ready(1'b1), .wr_addr(next_addr), .wr_data(next_data),
        .done(next_loaded), .fault(next_fault));
    wire frame_fault = (compact ? err4 : err8) || (paired && next_fault);
    assign in_ready = !fault && (loaded ? (paired && next_ready) : (compact ? r4 : r8));

    reg second;
    reg signed [7:0] bank0[0:255], bank1[0:255], weights[0:8191];
    wire signed [7:0] x[0:255];
    genvar u;
    generate for (u=0;u<256;u=u+1) begin: select_input
        assign x[u] = second ? bank1[u] : bank0[u];
    end endgenerate
    integer lane;
    always @(posedge clk) if (!reset && next_wr)
        for (lane=0;lane<4;lane=lane+1)
            bank1[4*next_addr+lane] <= next_data[8*lane+:8];
    reg signed [7:0] n1[0:255], q[0:255], k[0:255], v[0:255];
    reg signed [15:0] scores[0:255];
    reg signed [7:0] prob[0:255], ctx[0:255], proj[0:255], r1[0:255], n2[0:255];
    reg signed [7:0] up[0:511], act[0:511], down[0:255], y[0:255];
    reg [13:0] available;
    integer z;
    always @(posedge clk) begin
        if (reset) available <= 0;
        else if (wr) begin
            if (addr < 64) begin
                for (z=0;z<4;z=z+1) bank0[4*addr+z] <= data[8*z+:8];
                available <= available + 4;
            end else if (compact) begin
                for (z=0;z<8;z=z+1)
                    weights[8*(addr-64)+z] <= {{4{data[4*z+3]}},data[4*z+:4]};
                available <= available + 8;
            end else begin
                for (z=0;z<4;z=z+1) weights[4*(addr-64)+z] <= data[8*z+:8];
                available <= available + 4;
            end
        end
    end

    // Thresholds use *committed, expanded bytes*. Read no partially written region.
    function automatic integer threshold(input integer phase);
        case (phase)
            N1: threshold=256;
            Q: threshold=1280;
            K: threshold=2304;
            V,SCORE,PROB,CTX: threshold=3328;
            PROJ,RES1,N2: threshold=4352;
            U0: threshold=5376;
            U1,ACT: threshold=6400;
            default: threshold=8448;
        endcase
    endfunction
    function automatic integer pairs(input integer phase);
        case (phase)
            SCORE,CTX: pairs=4;
            DOWN: pairs=32;
            default: pairs=16;
        endcase
    endfunction
    function automatic integer rounded(input integer a,b);
        rounded = a<0 ? -((-a+b/2)/b) : (a+b/2)/b;
    endfunction
    function automatic integer clip(input integer a);
        clip = a < -127 ? -127 : (a > 127 ? 127 : a);
    endfunction
    // Compare squared half-integer boundaries using a fixed seven-step search.
    function automatic integer rms(input integer a,den);
        integer lo,hi,mid,j;
        reg signed [63:0] lhs,rhs;
        begin
            lhs = 64'sd131072*a*a;
            lo=0; hi=127;
            for (j=0;j<7;j=j+1) begin
                mid=(lo+hi+1)/2;
                rhs=64'sd1*den*(2*mid-1)*(2*mid-1);
                if (lhs>=rhs) lo=mid; else hi=mid-1;
            end
            rms=a<0 ? -lo : lo;
        end
    endfunction
    `include "exp.svh"

    reg [4:0] phase;
    reg [5:0] row, term, word_index;
    reg [4095:0] operand_a, operand_b;
    reg operand_valid, draining, core_error;
    // A column pair of W2 is 32 rows x two bytes, repeated across all eight tokens.
    wire [13:0] needed = phase==DOWN && stream_down ?
                          6400 + 64*(term+1) : threshold(phase);
    wire can_run = overlap ? (available >= needed) : loaded;
    wire first = term==0, last = term+1==pairs(phase);
    wire beat_ready, vector_valid, vector_error;
    wire [8191:0] results;
    assign fault = !reset && (frame_fault || core_error);
    m12_array engine (
        .clk(clk), .reset(reset || fault),
        .in_valid(operand_valid), .in_ready(beat_ready), .in_first(first), .in_last(last),
        .in_a(operand_a), .in_b(operand_b), .out_valid(vector_valid), .out_ready(1'b1),
        .out_data(results), .out_fault(vector_error));
    assign out_valid = !reset && !fault && phase==SEND;
    assign out_last = out_valid && word_index==63;
    assign out_data = {y[4*word_index+3],y[4*word_index+2],y[4*word_index+1],y[4*word_index]};

    // Stripe every token over four islands. In the score matrix the eight
    // lanes within an island enumerate sources rather than output channels.
    task automatic gather(input integer p, j);
        integer i,t,h,d,b,a,o;
        reg [15:0] ax,bx;
        begin
            for (i=0;i<256;i=i+1) begin
                t=i/32; h=(i/8)%4; d=i%32;
                a=32*t+2*j;
                case (p)
                    Q,K,V: begin
                        b=1024*(p-Q)+32*d+2*j;
                        ax={n1[a+1],n1[a]}; bx={weights[b+1],weights[b]};
                    end
                    SCORE: begin
                        a=32*t+8*h+2*j;
                        b=32*(i%8)+8*h+2*j;
                        ax={q[a+1],q[a]}; bx={k[b+1],k[b]};
                    end
                    CTX: begin
                        a=32*t+8*h+2*j; b=64*j+d;
                        ax={prob[a+1],prob[a]}; bx={v[b+32],v[b]};
                    end
                    PROJ: begin
                        b=3072+32*d+2*j;
                        ax={ctx[a+1],ctx[a]}; bx={weights[b+1],weights[b]};
                    end
                    U0,U1: begin
                        o=d+32*(p-U0);
                        b=4096+32*o+2*j;
                        ax={n2[a+1],n2[a]}; bx={weights[b+1],weights[b]};
                    end
                    default: begin
                        a=64*t+2*j; b=6144+(stream_down ? 64*j+2*d : 64*d+2*j);
                        ax={act[a+1],act[a]}; bx={weights[b+1],weights[b]};
                    end
                endcase
                operand_a[16*i+:16] <= ax;
                operand_b[16*i+:16] <= bx;
            end
        end
    endtask

    integer i,base,peak,total,den,tmp,dot;
    integer mass[0:7];
    always @(posedge clk) begin
        if (reset) begin
            phase<=N1; row<=0; term<=0; word_index<=0; done<=0; second<=0;
            operand_valid<=0; draining<=0; core_error<=0;
        end else if (fault) begin
            phase<=STOP; operand_valid<=0; draining<=0;
        end else if (can_run) begin
            case (phase)
                N1,N2: begin
                    base=row*32;
                    den=32;
                    for (i=0;i<32;i=i+1) begin
                        tmp = phase==N1 ? $signed(x[base+i]) : $signed(r1[base+i]);
                        den=den+tmp*tmp;
                    end
                    for (i=0;i<32;i=i+1) begin
                        if (phase==N1) n1[base+i] <= rms(x[base+i],den);
                        else n2[base+i] <= rms(r1[base+i],den);
                    end
                    if (row==7) begin row<=0; phase<=phase+1; end
                    else row<=row+1;
                end
                PROB: begin
                    base=8*row;
                    peak=-32768;
                    for (i=0;i<8;i=i+1)
                        if (i<=row/4 && $signed(scores[base+i])>peak) peak=$signed(scores[base+i]);
                    total=0;
                    for (i=0;i<8;i=i+1) begin
                        mass[i]=(i<=row/4) ? exp_q(peak-$signed(scores[base+i])) : 0;
                        total=total+mass[i];
                    end
                    for (i=0;i<8;i=i+1) prob[base+i] <= rounded(127*mass[i],total);
                    if (row==31) begin row<=0; phase<=CTX; end
                    else row<=row+1;
                end
                Q,K,V,SCORE,CTX,PROJ,U0,U1,DOWN: begin
                    if (!draining && !operand_valid) begin
                        gather(phase,term);
                        operand_valid<=1;
                    end
                    if (operand_valid && beat_ready) begin
                        operand_valid<=0;
                        if (last) draining<=1;
                        else term<=term+1;
                    end
                    if (vector_valid) begin
                        if (vector_error || !draining) core_error<=1;
                        for (i=0;i<256;i=i+1) begin
                            dot=$signed(results[32*i+:32]);
                            case (phase)
                                Q: q[i] <= clip(rounded(dot,16));
                                K: k[i] <= clip(rounded(dot,16));
                                V: v[i] <= clip(rounded(dot,16));
                                SCORE: scores[i] <= rounded(dot,181);
                                CTX: ctx[i] <= clip(rounded(dot,127));
                                PROJ: proj[i] <= clip(rounded(dot,32));
                                U0,U1: up[64*(i/32)+32*(phase-U0)+i%32] <= clip(rounded(dot,16));
                                DOWN: down[i] <= clip(rounded(dot,32));
                            endcase
                        end
                        term<=0; draining<=0; phase<=phase+1;
                    end
                end
                RES1: begin
                    for (i=0;i<256;i=i+1) r1[i]<=clip($signed(x[i])+$signed(proj[i]));
                    phase<=N2;
                end
                ACT: begin
                    for (i=0;i<512;i=i+1) act[i]<=$signed(up[i])>0 ? up[i] : 8'd0;
                    phase<=DOWN;
                end
                Y: begin
                    for (i=0;i<256;i=i+1) y[i]<=clip($signed(r1[i])+$signed(down[i]));
                    phase<=SEND;
                end
                SEND: if (out_ready) begin
                    if (out_last && paired && !second) begin
                        if (next_loaded) begin second<=1; phase<=N1; end
                        else phase<=NEXT;
                        word_index<=0;
                    end else if (out_last) begin done<=1; phase<=STOP; end
                    else word_index<=word_index+1;
                end
                NEXT: if (next_loaded) begin second<=1; phase<=N1; end
                default: phase<=STOP;
            endcase
        end
    end
endmodule
