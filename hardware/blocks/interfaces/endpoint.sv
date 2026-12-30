`timescale 1ns/1ps
`default_nettype none
// One buffered request/response port and one X288 attention head.
// Byte addresses. A request commits once, on req_valid && req_ready.
module endpoint (
    input wire clk, rst,
    input wire req_valid, output wire req_ready,
    input wire req_write, input wire [11:0] req_addr,
    input wire [31:0] req_wdata, input wire [3:0] req_wstrb,
    output reg rsp_valid, input wire rsp_ready,
    output reg [31:0] rsp_rdata, output reg rsp_error, output wire irq
);
    localparam [11:0] ID=0, CMD=4, STATUS=8, CFG=12, IRQ_EN=16, LIMIT=20,
        COUNT=24, DATA=28, CYCLES=32, DEN_LO=36, DEN_HI=40, NEED=44;
    localparam [31:0] CLEAR=1, START=2, ACK=4, ABORT=8, NEXT_Q=16;
    localparam [1:0] IDLE=0, CONFIGURE=1, FEED=2, WAIT_RESULT=3;
    reg [1:0] phase;
    reg reuse_kv;
    reg configured, done, pending, irq_en, timeout_hit, aborted, kill;
    reg [20:0] cfg;
    reg [31:0] limit, cycles;
    reg [15:0] count;
    reg [54:0] denominator;
    reg [6:0] flags;
    reg [2047:0] answer, q;
    reg [1599:0] fragment;
    reg [5:0] part;
    reg keep;
    reg [9:0] pos;
    reg [1632:0] image [0:1023];
    wire [1632:0] record = image[pos];
    wire last = (pos[9:4] == cfg[5:0]) && (&pos[3:0]);
    wire busy = phase!=IDLE;
    wire [15:0] expected = configured ? (reuse_kv ? 16'd64 : 16'd64 + (16'd1+{10'b0,cfg[5:0]})*16'd832) : 16'd0;
    wire full = configured && count==expected;
    wire [31:0] status = {18'b0,configured,aborted,timeout_hit,full,pending,flags,done,busy};
    assign irq = !rst && irq_en && pending;
    assign req_ready = !rst && (!rsp_valid || rsp_ready);
    wire accept = req_valid && req_ready;
    wire cfg_ok = !(|req_wdata[31:21]) && (!req_wdata[18] || req_wdata[17])
        && !(req_wdata[19] && req_wdata[20])
        && !(req_wdata[17] && (req_wdata[19] || req_wdata[20]));

    wire c_ready, d_ready, result_valid;
    wire [54:0] result_den;
    wire [6:0] result_flags;
    wire [2047:0] result;
    head128 head (
        .clk(clk), .rst(rst || kill),
        .cfg_valid(phase==CONFIGURE), .cfg_ready(c_ready),
        .cfg_last_group(cfg[5:0]), .cfg_query(cfg[15:6]), .cfg_causal(cfg[16]),
        .cfg_auto(cfg[17]), .cfg_extend(cfg[18]), .cfg_coarse(cfg[19]),
        .cfg_wide(cfg[20]), .cfg_q_bf16(q),
        .in_valid(phase==FEED), .in_ready(d_ready),
        .in_k(record[815:0]), .in_v(record[1631:816]),
        .in_keep(record[1632]), .in_last(last),
        .out_valid(result_valid), .out_ready(1'b1),
        .out_values(result), .out_denominator(result_den),
        .out_error(result_flags[0]), .out_empty(result_flags[1]),
        .clipped_score(result_flags[2]), .clipped_value(result_flags[3]),
        .out_score_wide(result_flags[4]), .out_value_wide(result_flags[5]),
        .out_value_extra(result_flags[6])
    );

    reg reject;
    reg [31:0] readback;
    always @* begin
        readback=0;
        reject=0;
        if(req_write) begin
            case(req_addr)
                CMD: case(req_wdata)
                    CLEAR: reject=busy;
                    START: reject=busy || done || !full;
                    ACK:   reject=!pending;
                    ABORT: reject=!busy;
                    // One reuse only, after an acknowledged, valid first query.
                    NEXT_Q: reject=busy || !done || pending || !full || flags[0] || reuse_kv;
                    default: reject=1;
                endcase
                IRQ_EN: reject=|req_wdata[31:1];
                LIMIT: reject=busy;
                CFG: reject=busy || done || reuse_kv || count!=0 || !cfg_ok;
                DATA: reject=busy || done || !configured || full ||
                    (count>=64 && part==0 && (|req_wdata[31:1]));
                default: reject=1;
            endcase
            if(req_wstrb!=4'hf) reject=1;
        end else begin
            case(req_addr)
                ID: readback=32'h58323838;
                STATUS: readback=status;
                CFG: readback={11'd0,cfg};
                IRQ_EN: readback={31'd0,irq_en};
                LIMIT: readback=limit;
                COUNT: readback={16'd0,count};
                CYCLES: readback=cycles;
                DEN_LO: begin reject=!done; readback=denominator[31:0]; end
                DEN_HI: begin reject=!done; readback={9'b0,denominator[54:32]}; end
                NEED: readback={16'd0,expected};
                default: begin
                    if(req_addr[11:8]==4'h1 && req_addr[1:0]==0 && done)
                        readback=answer[{req_addr[7:2],5'b0} +: 32];
                    else reject=1;
                end
            endcase
        end
    end
    wire write = accept && req_write && !reject;
    wire cancel = write && req_addr==CMD && req_wdata==ABORT;
    wire expired = (limit!=0 && cycles>=limit-1 && !result_valid);
    wire clear_image = write && req_addr==CMD && req_wdata==CLEAR;
    wire store_record = write && req_addr==DATA && count>=64 && part==51;
    // No reset port on payload storage. NEXT_Q retains a fully written KV image.
    // Reset, CLEAR, errors and cancellation require a fresh full load.
    always @(posedge clk) begin
        if(store_record) image[pos] <= {keep,req_wdata,fragment};
        if(write && req_addr==DATA) begin
            if(count<64) q<={req_wdata,q[2047:32]};
            else if(part==0) keep<=req_wdata[0];
            else if(part!=51) fragment<={req_wdata,fragment[1599:32]};
        end
    end
    always @(posedge clk) begin
        if(rst) begin
            rsp_valid<=0;
            rsp_error<=0;
            rsp_rdata<=0;
        end else if(req_ready) begin
            rsp_valid<=req_valid;
            if(req_valid) begin
                rsp_error<=reject;
                rsp_rdata<=reject ? 32'b0 : readback;
            end
        end
    end
    always @(posedge clk) begin
        if(rst) begin
            irq_en<=0;
            limit<=0;
        end else if(write) begin
            if(req_addr==IRQ_EN) irq_en<=req_wdata[0];
            if(req_addr==LIMIT) limit<=req_wdata;
        end
        kill<=0;
        if(rst || clear_image) begin
            phase<=IDLE;
            configured<=0;
            reuse_kv<=0;
            cfg<=0;
            count<=0;
            pos<=0;
            part<=0;
            cycles<=0;
            pending<=0;
            done<=0;
            flags<=0;
            timeout_hit<=0;
            aborted<=0;
        end else if(busy) begin
            cycles<=cycles+1;
            // Host ABORT wins a simultaneous completion. A result available
            // exactly at LIMIT wins the watchdog. Reset the core next edge.
            if(cancel || expired || result_valid) begin
                phase<=IDLE;
                done<=1;
                pending<=1;
                timeout_hit<=expired && !cancel;
                aborted<=cancel;
                kill<=cancel || expired;
                if(cancel || expired || result_flags[0]) begin
                    flags<=7'b1;
                    denominator<=0;
                    answer<=0;
                end else begin
                    flags<=result_flags;
                    denominator<=result_den;
                    answer<=result;
                end
            end else if(phase==CONFIGURE && c_ready) phase<=FEED;
            else if(phase==FEED && d_ready) begin
                if(last) phase<=WAIT_RESULT;
                else pos<=pos+1;
            end
        end else if(write) begin
            case(req_addr)
                CMD: begin
                    if(req_wdata==START) begin
                        phase<=CONFIGURE;
                        cycles<=0;
                        pos<=0;
                    end else if(req_wdata==NEXT_Q) begin
                        reuse_kv<=1;
                        done<=0;
                        flags<=0;
                        cycles<=0;
                        count<=0;
                        pos<=0;
                        part<=0;
                    end else if(req_wdata==ACK) pending<=0;
                end
                CFG: begin cfg<=req_wdata[20:0]; configured<=1; end
                DATA: begin
                    count<=count+1;
                    if(count>=64) begin
                        if(part==51) begin part<=0; pos<=pos+1; end
                        else part<=part+1;
                    end
                end
                default: begin end
            endcase
        end
    end
endmodule
`default_nettype wire
