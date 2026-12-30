`timescale 1ns/1ps
`default_nettype none
// Each descriptor computes up to (4*D) x (4*D) outputs with K=16*groups.
// D is a power of two, 2..32. The production study uses D=32.
// One 2D scatter packet contains A[0..7], A scales, W[0..7], W scales.
// Low index is least significant. Within a group the step increases first.
module xcluster #(parameter D=32, parameter ISOLATE=2, parameter COMPACT=2)(
    input wire clk, rst,
    input wire cmd_valid, output wire cmd_ready,
    input wire cmd_slot, cmd_reuse, cmd_relu, cmd_resume, cmd_more,
    input wire [7:0] cmd_m, cmd_n,
    input wire [6:0] cmd_groups,
    input wire [31:0] cmd_ga, cmd_gw, cmd_bias,
    input wire dma_valid, output wire dma_ready,
    input wire [1151:0] dma_words,
    output wire out_valid, input wire out_ready,
    output wire [D*32-1:0] out_data, output wire [D-1:0] out_keep,
    output wire [7:0] out_row, out_col, output wire out_last,
    output reg done, error, done_slot,
    output wire busy, output wire read_fire, issue_fire, write_a, write_w
);
    localparam LOGD=$clog2(D);
    localparam IDLE=0, RUN=1, SEND=2;
    reg [1:0] state;
    reg active, partial, resume_sum, more, qresume, qmore;
    reg [7:0] m,n;
    reg [6:0] groups;
    reg [31:0] gain, bias;
    reg relu;
    reg [10:0] tick, read_index, issue_index, last_tick;
    reg [7:0] qm,qn;
    reg [4:0] period;
    // At least five clocks separate two uses of a phase. The accumulator
    // writes on the fourth edge after reading its inputs. No forwarding.
    wire [7:0] taller=qm>qn?qm:qn;
    wire [4:0] packets=(taller+9'd7)>>3;
    wire [4:0] next_period = (COMPACT==0 || qm>D) ? 5'd16 :
        (COMPACT==1 ? (qn<=64 ? 5'd8:5'd16) : (packets<5 ? 5'd5:packets));
    function automatic [10:0] advance_index(input [10:0] idx,input [4:0] span_len);
        advance_index=({1'b0,idx[3:0]}+5'd1>=span_len) ?
                      {idx[10:4]+7'd1,4'b0} : idx+11'd1;
    endfunction
    reg [7:0] row,col;
    reg tile_bad;
    // The single pending descriptor is ordered behind the running descriptor.
    reg pending, loading, qslot,qreuse,qrelu,qbad;

    reg [6:0] qgroups;
    reg [31:0] qgain,qbias;
    reg [5:0] wg;
    reg [3:0] ws;
    reg [1:0] resident;
    reg [7:0] wn [0:1];
    reg [6:0] wgroups [0:1];
    wire [31:0] global_gain;
    xmul scale_pair(.a(cmd_ga),.b(cmd_gw),.y(global_gain));
    wire reject = cmd_m==0 || cmd_n==0 || cmd_m>4*D || cmd_n>4*D ||
                  cmd_groups==0 || cmd_groups>64 || cmd_ga[31] || cmd_gw[31] ||
                  cmd_ga[30:0]==0 || cmd_gw[30:0]==0 || &global_gain[30:23] ||
                  global_gain[30:0]==0 || &cmd_bias[30:23] ||
                  (cmd_reuse && (!resident[cmd_slot] || wn[cmd_slot]!=cmd_n ||
                                                     wgroups[cmd_slot]!=cmd_groups));
    assign cmd_ready = !rst && !loading && !pending && (state==IDLE || cmd_slot!=active);
    assign dma_ready = !rst && loading;
    assign busy = state!=IDLE || pending || loading;
    wire [7:0] span = qreuse || qm>qn ? qm : qn;
    wire [7:0] wrow={1'b0,ws,3'b000};
    assign write_a = dma_ready && dma_valid && wrow<qm;
    assign write_w = dma_ready && dma_valid && wrow<qn && !qreuse;
    wire [10:0] total={groups,4'b0000};
    // Two counters keep {group, phase}. Short windows skip unused phases.
    wire [7:0] rrow={1'b0,read_index[3:0],3'b000};
    assign read_fire = !rst && state==RUN && read_index<total && (rrow<m || rrow<n);
    wire [1151:0] words;
`ifdef X288_DIRECT
    xsram_direct
`else
    xsram_wide
`endif
    mem(.clk(clk),.we_a(write_a),.we_b(write_w),
        .wslot(qslot),.wgroup(wg),.wstep(ws),.wwords(dma_words),
        .re(read_fire),.slot(active),.k_group(read_index[9:4]),.step(read_index[3:0]),.words(words));

    // Two alternating panel buffers allow group g+1 to load during group g.
    reg [63:0] ac [0:255], wc [0:255];
    reg [7:0] ascale [0:255], wscale [0:255];
    reg [4:0] burst;
    reg capture;
    integer z;
    always @(posedge clk) begin
        capture <= read_fire;
        burst <= read_index[4:0];
        if (!rst && capture) begin
            for(z=0;z<8;z=z+1) begin
                ac[{burst,3'b0}+z] <= words[z*64 +: 64];
                ascale[{burst,3'b0}+z] <= words[512+z*8 +: 8];
                wc[{burst,3'b0}+z] <= words[576+z*64 +: 64];
                wscale[{burst,3'b0}+z] <= words[1088+z*8 +: 8];
            end
        end
    end
    wire [10:0] lead = period+11'd1;
    wire [3:0] phase=issue_index[3:0];
    wire panel=issue_index[4];
    wire [7:0] i0=phase[3:2]*D, j0=phase[1:0]*D;
    assign issue_fire = !rst && state==RUN && tick>=lead && issue_index<total && i0<m && j0<n;
    // Abstract low-phase latch. Replace with a characterized ICG on ASIC
    // or a clock-enable implementation on FPGA before physical use.
    // With fewer than D input rows, leave the unused PE rows stopped.
    // The mask stays fixed for the duration of a command, including drain.
    wire [D*D-1:0] faults;
    wire [31:0] values [0:D*D-1];
    wire [3:0] selected={row[LOGD+1:LOGD],col[LOGD+1:LOGD]};
    genvar i,j;
    generate for(i=0;i<D;i=i+1) begin: act
        reg allow_clock;
        always @(*) if (!clk) allow_clock <= rst || (state==RUN && (ISOLATE==0 || i<m));
        wire array_clk=clk && allow_clock;
        wire [7:0] ai=i0+i;
        wire [7:0] aa={panel,ai[6:0]};
        for(j=0;j<D;j=j+1) begin: weight
            wire [7:0] wi=j0+j;
            wire [7:0] wa={panel,wi[6:0]};
            wire useful=(ai<m && wi<n && issue_fire);
            xpe #(.ISOLATE(ISOLATE)) pe(.clk(array_clk),.rst(rst),.issue(issue_fire),
                .first(!resume_sum && issue_index<16),.phase(phase),.useful(useful),
                .a(ac[aa]),.w(wc[wa]),.sa(ascale[aa]),.sw(wscale[wa]),
                .read_phase(selected),.value(values[i*D+j]),.fault(faults[i*D+j]));
        end
    end endgenerate

    // A vector post-processing unit consumes one D-wide row fragment per beat.
    assign out_row=row;
    assign out_col=col;
    assign out_valid= !rst && state==SEND;
    assign out_last= out_valid && row+1>=m && col+D>=n;
    generate for(j=0;j<D;j=j+1) begin: post
        wire [31:0] raw=values[row[LOGD-1:0]*D+j];
        wire [31:0] scaled, shifted;
        xmul apply_gain(.a(raw),.b(gain),.y(scaled));
        xadd offset(.a(scaled),.b(bias),.y(shifted));
        wire [31:0] y=(bias[30:0]==0)?scaled:shifted;
        assign out_keep[j]=out_valid && col+j<n;
        assign out_data[32*j +:32] = !out_keep[j] || (relu && y[31]) ? 32'b0 : y;
    end endgenerate

    always @(posedge clk) begin
        if(rst) begin
            state<=IDLE; partial<=0; resume_sum<=0; more<=0; pending<=0; loading<=0; resident<=0; active<=0;
            done<=0; error<=0; done_slot<=0; tile_bad<=0; tick<=0; row<=0; col<=0;
            period<=16; last_tick<=0; read_index<=0; issue_index<=0;
            wg<=0; ws<=0; m<=0; n<=0; groups<=0; gain<=0; bias<=0; relu<=0;
        end else begin
            done<=0; error<=0;
            if(cmd_ready && cmd_valid) begin
                qslot<=cmd_slot; qm<=cmd_m; qn<=cmd_n; qgroups<=cmd_groups;
                qgain<=global_gain; qbias<=cmd_bias; qrelu<=cmd_relu; qreuse<=cmd_reuse;
                qmore<=cmd_more; qresume<=cmd_resume; qbad<=reject; pending<=reject; loading<=!reject; wg<=0; ws<=0;
                if(!cmd_reuse && !reject) resident[cmd_slot]<=0;
            end
            if(dma_ready && dma_valid) begin
                if(wrow+8>=span) begin
                    ws<=0;
                    if(wg+1>=qgroups) begin
                        loading<=0; pending<=1;
                        if(!qreuse) begin
                            resident[qslot]<=1; wn[qslot]<=qn; wgroups[qslot]<=qgroups;
                        end
                    end else wg<=wg+1'b1;
                end else ws<=ws+1'b1;
            end
            case(state)
                IDLE: if(pending) begin
                    pending<=0; done_slot<=qslot;
                    // The previous command must have committed an unfinished tile of the same shape.
                    if(qbad || (qresume && (!partial || m!=qm || n!=qn))) begin
                        done<=1; error<=1; partial<=0;
                    end
                    else begin
                        active<=qslot; resume_sum<=qresume; more<=qmore; partial<=0; m<=qm; n<=qn; groups<=qgroups;
                        gain<=qgain; bias<=qbias; relu<=qrelu;
                        period<=next_period;
                        last_tick<=(qgroups+11'd1)*next_period+11'd9;
                        read_index<=0; issue_index<=0;
                        tick<=0; tile_bad<=0; state<=RUN;
                    end
                end
                RUN: begin
                    tick<=tick+1'b1;
                    if(read_index<total) read_index<=advance_index(read_index,period);
                    if(tick>=lead && issue_index<total) issue_index<=advance_index(issue_index,period);
                    if(|faults) tile_bad<=1;
                    if(tick==last_tick) begin
                        if(tile_bad || |faults) begin
                            resident[active]<=0; state<=IDLE; done<=1; error<=1;
                        end else if(more) begin state<=IDLE; done<=1; partial<=1;
                        end else begin state<=SEND; row<=0; col<=0; end
                    end
                end
                SEND: if(out_ready) begin
                    if(out_last) begin state<=IDLE; done<=1; end
                    else if(col+D>=n) begin row<=row+1'b1; col<=0; end
                    else col<=col+D;
                end
                default: state<=IDLE;
            endcase
        end
    end
endmodule
`default_nettype wire
