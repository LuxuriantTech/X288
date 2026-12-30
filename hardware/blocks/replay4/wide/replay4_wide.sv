`timescale 1ns/1ps
`default_nettype none
// Streaming cluster, 2/4/8/16/32 PEs on each side. M <= 16*D, N <= 4*D.
// A row and W row each contribute one block of 16 E2M1 codes plus one scale.
// The two buffers alternate by K group. The high DMA half carries eight W
// rows, then eight extra A rows once all W for the group have arrived.
// Experimental sibling. ROWS=1 preserves the original port widths.
// ROWS=2 pairs even and odd rows within a column group. Since D is even,
// the two rows select one common phase and different physical PEs.
module replay4_wide #(parameter D=32, parameter ROWS=1) (
    input wire clk, rst,
    input wire cmd_valid, output wire cmd_ready,
    input wire [9:0] cmd_m, input wire [7:0] cmd_n,
    input wire [6:0] cmd_groups,
    input wire cmd_resume, cmd_more, cmd_relu,
    input wire [31:0] cmd_ga, cmd_gw, cmd_bias,
    input wire dma_valid, output wire dma_ready, input wire [1151:0] dma_words,
    output wire out_valid, input wire out_ready,
    output wire [ROWS*D*32-1:0] out_data, output wire [ROWS*D-1:0] out_keep,
    output wire [9:0] out_row, output wire [7:0] out_col, output wire out_last,
    output reg done, error,
    output wire issue_fire, take_weights, write_a, write_a2, write_w
);
    localparam L = $clog2(D);
    localparam IDLE=0, RUN=1, FLUSH=2, SEND=3;
    reg [1:0] state;
    reg [9:0] m, row;
    reg [7:0] n, col;
    reg [6:0] groups, loaded, consumed;
    reg [5:0] beat;
    reg [1:0] page, last_page;
    reg [3:0] phase, wait_count;
    reg partial, resume_sum, more, relu, bad;
    reg [31:0] gain, bias;
    wire [31:0] next_gain;
    xmul product(.a(cmd_ga), .b(cmd_gw), .y(next_gain));
    wire reject = cmd_m == 0 || cmd_n == 0 || cmd_m > 16*D || cmd_n > 4*D ||
                  cmd_groups == 0 || cmd_groups > 64 || cmd_ga[31] || cmd_gw[31] ||
                  next_gain[30:0] == 0 || &next_gain[30:23] || &cmd_bias[30:23] ||
                  (cmd_resume != partial) || (cmd_resume && (m != cmd_m || n != cmd_n));
    assign cmd_ready = !rst && state == IDLE;
    // loaded counts complete panels, consumed counts fully issued panels.
    // With a two-panel lead neither written slot may be touched by DMA.
    assign dma_ready = !rst && state == RUN && loaded < groups && loaded < consumed + 8'd2;
    wire push = dma_ready && dma_valid;
    wire [9:0] wbase = {1'b0,beat,3'b000};
    wire [9:0] padded_n = ({2'b0,n}+10'd7) & 10'h3f8;
    wire extra = wbase >= padded_n;
    wire [9:0] base = extra ? wbase+(wbase-padded_n) : wbase;
    wire group_end = wbase+8 >= n && base+(extra ? 16 : 8) >= m;
    assign write_a = push && base < m;
    assign write_a2 = push && extra && base+8 < m;
    assign write_w = push && !extra;
    reg [71:0] activations [0:32*D-1];
    reg [71:0] weights [0:8*D-1];
    integer k;
    always @(posedge clk) begin
        for (k=0;k<8;k=k+1) begin
            if (write_a) activations[loaded[0]*(16*D)+base+k]
                <= {dma_words[512+8*k +:8],dma_words[64*k +:64]};
            if (write_a2) activations[loaded[0]*(16*D)+base+8+k]
                <= {dma_words[1088+8*k +:8],dma_words[576+64*k +:64]};
            if (write_w) weights[loaded[0]*(4*D)+wbase+k]
                <= {dma_words[1088+8*k +:8],dma_words[576+64*k +:64]};
        end
    end

    assign issue_fire = !rst && state == RUN && consumed < loaded;
    wire [9:0] a0 = {page,phase[3:2]} * D;
    wire [7:0] w0 = phase[1:0] * D;
    wire [D*D-1:0] faults, takes;
    wire [31:0] values [0:D*D-1];
    // The W cache belongs to the v0.3 PE. All rows see the same column
    // broadcast, including masked PEs, so only one external word per column.
    assign take_weights = takes[0];
    wire [1:0] selected_page = row[L+3:L+2];
    wire [3:0] selected_phase = {row[L+1:L],col[L+1:L]};
    wire [71:0] left [0:D-1], right [0:D-1];
    genvar i,j;
    generate for(i=0;i<D;i=i+1) begin: lanes
        assign left[i] = activations[consumed[0]*(16*D)+a0+i];
        assign right[i] = weights[consumed[0]*(4*D)+w0+i];
    end endgenerate
    // The latch keeps the clock stopped while results are being read.
    // It models an ASIC clock gate. A mapped implementation must use an ICG.
    reg clock_on;
    always @(*) if (!clk) clock_on <= rst || state == RUN || state == FLUSH;
    wire pe_clk = clk && clock_on;
    generate for(i=0;i<D;i=i+1) begin: rows
        for(j=0;j<D;j=j+1) begin: cols
            wire active = issue_fire && a0+i < m && w0+j < n;
            xpe_replay pe(.clk(pe_clk),.rst(rst),.issue(issue_fire),
                .first(!resume_sum && consumed == 0),.useful(active),.page(page),.phase(phase),
                .a(left[i][63:0]),.sa(left[i][71:64]),.w(right[j][63:0]),.sw(right[j][71:64]),
                .read_page(selected_page),.read_phase(selected_phase),.value(values[i*D+j]),
                .fault(faults[i*D+j]),.weight_take(takes[i*D+j]));
        end
    end endgenerate

    assign out_valid = !rst && state == SEND;
    assign out_row = row;
    assign out_col = col;
    assign out_last = out_valid && row+ROWS >= m && col+D >= n;
    generate for(j=0;j<ROWS*D;j=j+1) begin: output_lanes
        localparam JCOL=j%D;
        localparam JROW=j/D;
        wire [31:0] scaled, shifted;
        xmul apply_gain(.a(values[(row[L-1:0]+JROW)*D+JCOL]), .b(gain), .y(scaled));
        xadd offset(.a(scaled), .b(bias), .y(shifted));
        wire [31:0] y = bias[30:0] == 0 ? scaled : shifted;
        assign out_keep[j] = out_valid && row+JROW<m && col+JCOL<n;
        assign out_data[32*j +:32] = !out_keep[j] || (relu && y[31]) ? 32'b0 : y;
    end endgenerate

    always @(posedge clk) begin
        if (rst) begin
            state<=IDLE; done<=0; error<=0; partial<=0; bad<=0; resume_sum<=0;
            loaded<=0; consumed<=0; beat<=0; page<=0; phase<=0; row<=0; col<=0;
            groups<=0; last_page<=0; wait_count<=0; m<=0; n<=0;
            more<=0; relu<=0; gain<=0; bias<=0;
        end else begin
            done<=0; error<=0;
            if (state==RUN || state==FLUSH)
                if (|faults || (|takes != &takes)) bad<=1;
            case (state)
                IDLE: if (cmd_valid) begin
                    partial<=0;
                    if (reject) begin done<=1; error<=1; end
                    else begin
                        m<=cmd_m; n<=cmd_n; groups<=cmd_groups;
                        last_page<=(cmd_m-1'b1)>>(L+2);
                        more<=cmd_more; resume_sum<=cmd_resume;
                        gain<=next_gain; bias<=cmd_bias; relu<=cmd_relu;
                        loaded<=0; consumed<=0; beat<=0; page<=0; phase<=0;
                        bad<=0; state<=RUN;
                    end
                end
                RUN: begin
                    if (push) begin
                        if (group_end) begin beat<=0; loaded<=loaded+1'b1; end
                        else beat<=beat+1'b1;
                    end
                    if (issue_fire) begin
                        if (page == last_page) begin
                            page<=0;
                            phase<=phase+1'b1;
                            if (phase==15) begin
                                consumed<=consumed+1'b1;
                                if (consumed+1'b1 == groups) begin
                                    wait_count<=0;
                                    state<=FLUSH;
                                end
                            end
                        end else page<=page+1'b1;
                    end
                end
                FLUSH: begin
                    if (wait_count==8) begin
                        if (bad || |faults) begin state<=IDLE; done<=1; error<=1; end
                        else if (more) begin state<=IDLE; done<=1; partial<=1; end
                        else begin state<=SEND; row<=0; col<=0; end
                    end else wait_count<=wait_count+1'b1;
                end
                SEND: if (out_ready) begin
                    if (out_last) begin state<=IDLE; done<=1; end
                    else if (col+D >= n) begin row<=row+ROWS; col<=0; end
                    else col<=col+D;
                end
            endcase
        end
    end
endmodule
`default_nettype wire
