// Directed dual-stream test. The scoreboard observes transfers and predicts
// free contexts, placement, retirement, barriers and faults independently.
module tb_dispatch #(parameter CORES=8, parameter XOR_BANK=0);
    localparam LANES=4*CORES;
    reg clk=0, reset=1;
    always #5 clk = !clk;
    reg [1:0] in_valid=0, in_last=0;
    reg [159:0] in_data;
    wire [1:0] in_ready, idle, failed;
    reg host_req_valid=0, host_req_write=0, host_rsp_ready=1;
    reg [11:0] host_req_addr;
    reg [31:0] host_req_wdata;
    wire host_req_ready, host_rsp_valid, host_rsp_error;
    wire [31:0] host_rsp_rdata;
    m12_dispatch #(.CORES(CORES), .XOR_BANK(XOR_BANK)) dut (.*);

    // Independent one-entry scoreboards. D bit 7 identifies the source
    // stream in this test, even when a borrowed context returns an error.
    reg [79:0] entry [0:1];
    reg [1:0] full, fenced, errors, stalled;
    reg [159:0] previous_data;
    reg [1:0] previous_last;
    reg [LANES-1:0] owned, source;
    reg [3:0] code [0:LANES-1];
    integer ptr [0:1];
    integer predicted [0:1];
    integer retry=0, concurrent_retire=0, blocked_ports=0, read_holds=0;
    integer fault_mask=0, fault_on_borrow=0, refills=0;
    reg poison=0;
    reg [CORES-1:0] mem_stall;
    reg [44:0] request [0:CORES-1];
    reg [LANES-1:0] all_issued=0, stored;
    reg [11:0] dest [0:LANES-1];
    reg [31:0] value [0:LANES-1];
    integer slot, stores=0;
    wire [2*CORES-1:0] requester;
    genvar core;
    generate for (core=0;core<CORES;core=core+1) begin: taps
        assign requester[2*core+:2]=dut.cluster.cores[core].quad.mem_id;
    end endgenerate

    // Broadcast pairs yield 1.0 * 2.0 or 3 * 5 + (-2) * 4 per term.
    function automatic [31:0] expected_value(input integer stream, terms);
        if (stream) expected_value=7*terms;
        else case (terms)
            1: expected_value=32'h40000000;
            4: expected_value=32'h41000000;
            8: expected_value=32'h41800000;
            16: expected_value=32'h42000000;
            default: expected_value=32'hxxxxxxxx;
        endcase
    endfunction

    // Scan in software order, testing home slots on a first pass.
    function automatic integer choose(input integer stream, start, skip);
        integer pass, off, index;
        begin
            choose=-1;
            for (pass=0;pass<2;pass=pass+1)
                for (off=0;off<LANES;off=off+1) begin
                    index=(start*4+off)%LANES;
                    if (choose<0 && !owned[index] && index!=skip &&
                        (pass || ((index%4==3)==stream))) choose=index;
                end
        end
    endfunction
    integer waiting [0:1];
    integer issued [0:1];
    integer cycles=0, train_borrow=0, infer_borrow=0, ties=0, blocked=0;
    integer accepted=0, completed=0, simultaneous=0, peak=0;
    integer held_cycles=0, other_progress=0, flushed=0, errors_seen=0;
    integer i, s, available, expected, winner;
    reg [79:0] packet;
    reg next_winner;
    always @(posedge clk) begin
        cycles=cycles+1;
        if (cycles>12000) $fatal(1,"DISPATCH: timeout");
        if (reset) begin
            if ({in_ready,dut.cmd_valid} !== 0) $fatal(1,"DISPATCH: reset transfer");
            full=0; fenced=0; errors=0; owned=0; stalled=0; next_winner=0;
            waiting[0]=0; waiting[1]=0;
            ptr[0]=0; ptr[1]=0; mem_stall=0; stored=0;
            if ({host_req_ready,host_rsp_valid,dut.done_valid,dut.cluster.req_valid} !== 0)
                $fatal(1,"DISPATCH: reset leakage");
        end else begin
            if (failed !== errors) $fatal(1,"DISPATCH: sticky status");
            if (idle !== {waiting[1]==0,waiting[0]==0}) $fatal(1,"DISPATCH: idle accounting");
            if ((dut.cmd_valid & ~dut.cmd_ready) !== 0) $fatal(1,"DISPATCH: invalid grant");
            if (dut.cmd_ready !== ~owned) $fatal(1,"DISPATCH: ownership drift");
            if ((^dut.done_valid)===1'bx || (^dut.cmd_valid)===1'bx)
                $fatal(1,"DISPATCH: unknown transfer");
            if ($countones(owned)>peak) peak=$countones(owned);
            if ($countones(dut.done_valid)>1) concurrent_retire=concurrent_retire+1;
            for (i=0;i<CORES;i=i+1) begin
                if (dut.cluster.req_valid[i] && dut.cluster.req_ready[i] &&
                    dut.cluster.req_write[i]) begin
                    slot=4*i+requester[2*i+:2];
                    if (owned[slot]!==1 || stored[slot]!==0 || code[slot]!==0 ||
                        dut.cluster.req_addr[i*12+:12]!==dest[slot] ||
                        dut.cluster.req_wdata[i*32+:32]!==value[slot])
                        $fatal(1,"DISPATCH: unexpected store");
                    stored[slot]=1;
                    stores=stores+1;
                end
                if (mem_stall[i] && {dut.cluster.req_valid[i],dut.cluster.req_write[i],
                    dut.cluster.req_addr[i*12+:12],dut.cluster.req_wdata[i*32+:32]}
                    !== {1'b1,request[i]}) $fatal(1,"DISPATCH: memory stall stability");
                request[i]={dut.cluster.req_write[i],dut.cluster.req_addr[i*12+:12],
                            dut.cluster.req_wdata[i*32+:32]};
                mem_stall[i]=dut.cluster.req_valid[i] && !dut.cluster.req_ready[i];
                if (mem_stall[i]) blocked_ports=blocked_ports+1;
            end
            predicted[0]=full[0] ? choose(0,ptr[0],-1) : -1;
            predicted[1]=full[1] ? choose(1,ptr[1],-1) : -1;
            if (predicted[0]>=0 && predicted[0]==predicted[1]) begin
                predicted[!next_winner]=choose(!next_winner,ptr[!next_winner],predicted[0]);
                if (predicted[!next_winner]>=0) retry=retry+1;
            end
            available=$countones(dut.cmd_ready);
            expected=$countones(full);
            if (expected>available) expected=available;
            if ($countones(dut.cmd_valid)!=expected) $fatal(1,"DISPATCH: unused capacity");
            if (expected==2) simultaneous=simultaneous+1;
            issued[0]=0; issued[1]=0; winner=-1;
            for (i=0;i<LANES;i=i+1) if (dut.cmd_valid[i]) begin
                packet=dut.cmd_data[80*i+:80];
                s=packet[31];
                if (!full[s] || packet !== entry[s] || issued[s])
                    $fatal(1,"DISPATCH: packet lost or reordered");
                if (s==0 && i%4==3) train_borrow=train_borrow+1;
                if (s==1 && i%4!=3) infer_borrow=infer_borrow+1;
                if (i!=predicted[s]) $fatal(1,"DISPATCH: placement");
                ptr[s]=(i/4+1)%CORES;
                issued[s]=1; winner=s;
                owned[i]=1; source[i]=s; all_issued[i]=1;
                stored[i]=0; dest[i]=packet[35:24];
                value[i]=expected_value(s, packet[55:48]);
                code[i]=packet[55:48]==0 ? 1 :
                        packet[11:0]==4 ? 2 : poison ? 3 : 0;
                if (code[i]!=0 && (i%4==3)!=s) fault_on_borrow=fault_on_borrow+1;
                if (fenced[1-s]) other_progress=other_progress+1;
            end
            if (available==1 && full==3) begin
                if (winner!=next_winner) $fatal(1,"DISPATCH: last-slot fairness");
                next_winner=!next_winner;
                ties=ties+1;
            end
            for (s=0;s<2;s=s+1) begin
                if (stalled[s] && {in_valid[s],in_last[s],in_data[80*s+:80]} !==
                    {1'b1,previous_last[s],previous_data[80*s+:80]})
                    $fatal(1,"DISPATCH: driver changed stalled data");
                if (fenced[s] && in_valid[s]) blocked=blocked+1;
                if (in_ready[s] !== (!fenced[s] && (!full[s] || issued[s])))
                    $fatal(1,"DISPATCH: barrier or queue ready");
                if (issued[s]) full[s]=0;
                if (in_ready[s] && in_valid[s]) begin
                    if (issued[s]) refills=refills+1;
                    full[s]=1; fenced[s]=in_last[s];
                    entry[s]=in_data[80*s+:80];
                    waiting[s]=waiting[s]+1; accepted=accepted+1;
                end
            end
            stalled=in_valid & ~in_ready;
            if (|stalled) held_cycles=held_cycles+1;
            previous_last=in_last; previous_data=in_data;
            for (i=0;i<LANES;i=i+1) if (dut.done_valid[i]) begin
                if (!owned[i] || dut.done_code[4*i+:4] !== code[i])
                    $fatal(1,"DISPATCH: completion mismatch");
                if (stored[i] !== (code[i]==0)) $fatal(1,"DISPATCH: store count");
                s=source[i]; owned[i]=0; completed=completed+1;
                if (code[i]!=0) begin
                    fault_mask=fault_mask | (1 << code[i]);
                    errors[s]=1;
                    errors_seen=errors_seen+1;
                end
                waiting[s]=waiting[s]-1;
                if (waiting[s]==0) fenced[s]=0;
            end
        end
    end

    // Drive on falling edges and sample each transfer on the positive edge.
    task automatic send(input integer stream, dest, n, input integer last);
        reg [11:0] aa, bb, dd;
        reg [7:0] f, terms;
        begin
            aa=(n<0) ? 4 : stream ? 2 : 0; bb=aa+1; dd=512+128*stream+dest;
            f=stream; terms=(n<0) ? 1 : n;
            in_data[80*stream+:80]={f,8'd0,8'd0,terms,12'd0,dd,bb,aa};
            in_valid[stream]=1; in_last[stream]=last;
            do @(posedge clk); while (!in_ready[stream]);
            @(negedge clk);
            in_valid[stream]=0;
        end
    endtask
    task automatic burst(input integer stream, base, size, n);
        integer k;
        begin
            for (k=0;k<size;k=k+1) send(stream,base+k,n,k==size-1);
        end
    endtask
    task host(input integer wr, addr, input [31:0] word);
        begin
            host_rsp_ready=0;
            host_req_addr=addr; host_req_valid=1; host_req_write=wr; host_req_wdata=word;
            do @(posedge clk); while (!host_req_ready);
            @(negedge clk);
            host_req_valid=0;
            repeat (wr ? 1 : 3) begin
                if (host_rsp_valid!==1 || host_rsp_error!==0 ||
                    host_rsp_rdata!==(wr ? 32'd0 : word))
                    $fatal(1,"DISPATCH: stalled host response");
                read_holds=read_holds+1;
                @(negedge clk);
            end
            host_rsp_ready=1;
            if (host_rsp_valid!==1 || host_rsp_error!==0 || (!wr && host_rsp_rdata!==word))
                $fatal(1,"DISPATCH: SRAM word %d expected %h got %h",addr,word,host_rsp_rdata);
            @(negedge clk);
        end
    endtask
    task drain;
        begin
            while (idle !== 3) @(negedge clk);
            @(negedge clk);
        end
    endtask

    integer k;
    initial begin
        repeat (2) @(negedge clk);
        reset=0;
        host(1,0,32'h3f800000);
        host(1,1,32'h40000000);
        host(1,2,32'h0000fe03);
        host(1,3,32'h00000405);
        host(1,4,32'h7f800000);
        // Two independent barriers, with unequal stage lengths.
        fork
            begin burst(0,0,12,8); burst(0,12,2,1); end
            begin burst(1,0,4,2); burst(1,4,3,1); end
        join
        drain();
        for (k=0;k<12;k=k+1) host(0,512+k,32'h41800000);
        for (k=0;k<4;k=k+1) host(0,640+k,14);
        host(0,524,32'h40000000); host(0,644,7);
        // Fill all contexts from each stream alone, then sustain contention.
        burst(0,16,LANES,8);
        drain();
        burst(1,16,LANES,8);
        drain();
        fork
            burst(0,16,48,4);
            burst(1,16,48,4);
        join
        drain();
        for (k=0;k<48;k=k+1) begin
            host(0,528+k,32'h41000000);
            host(0,656+k,28);
        end
        // A count-zero job uses a borrowed lane. Check its sticky flag,
        // the next successful stage, and the untouched destination.
        host(1,640+64+CORES,32'h76543210);
        host(1,512+64,32'h76543210);
        host(1,512+65,32'h76543210);
        for (k=0;k<CORES;k=k+1) send(1,64+k,8,0);
        send(1,64+CORES,0,1);
        send(1,65+CORES,1,1);
        drain();
        if (failed !== 2) $fatal(1,"DISPATCH: borrowed failure");
        host(0,640+64+CORES,32'h76543210);
        host(0,640+65+CORES,7);
        // A nonfinite operand must fail before any store.
        send(0,64,-1,1);
        drain();
        if (failed !== 3) $fatal(1,"DISPATCH: training failure");
        host(0,512+64,32'h76543210);
        // Isolate parity attribution from previous sticky failures.
        reset=1;
        repeat (2) @(negedge clk);
        reset=0;
        // Corrupt the parity bit of the low nibble at address zero.
        poison=1;
        dut.cluster.storage.banks[0].u_parity.i_SRAM_1P_behavioral_bm_bist.memory[0][0]=
            ~dut.cluster.storage.banks[0].u_parity.i_SRAM_1P_behavioral_bm_bist.memory[0][0];
        send(0,65,1,1);
        drain();
        if (failed!==1) $fatal(1,"DISPATCH: parity attribution");
        poison=0;
        host(0,512+65,32'h76543210);
        host(1,0,32'h3f800000);
        // Both admission buffers are full behind long descriptors.
        fork
            burst(0,80,LANES/2+1,16);
            burst(1,80,LANES/2+1,16);
        join
        if (idle!==0 || full!==3 || !(&owned)) $fatal(1,"DISPATCH: flush setup");
        flushed=waiting[0]+waiting[1];
        reset=1;
        repeat (2) @(negedge clk);
        reset=0;
        repeat (12) @(negedge clk);
        if (idle!==3 || failed!==0) $fatal(1,"DISPATCH: reset residue");
        fork
            send(0,110,1,1);
            send(1,110,1,1);
        join
        drain();
        host(0,622,32'h40000000); host(0,750,7);
        if (completed+flushed!=accepted || !blocked || !other_progress ||
            !train_borrow || !infer_borrow || ties<2 || !simultaneous || errors_seen!=3 || fault_mask!=14 ||
            !(&all_issued) || peak!=LANES || !blocked_ports || !refills ||
            stores!=completed-errors_seen || !retry ||
            !concurrent_retire || !read_holds || !fault_on_borrow)
            $fatal(1,"DISPATCH: coverage");
        $display("PASS accepted=%0d completed=%0d flushed=%0d errors=%0d train_borrow=%0d infer_borrow=%0d ties=%0d dual=%0d barrier_stalls=%0d other_progress=%0d held_cycles=%0d cycles=%0d peak=%0d retries=%0d concurrent_retire=%0d blocked_ports=%0d host_stalls=%0d refills=%0d fault_mask=%0d borrowed_faults=%0d stores=%0d",
                 accepted,completed,flushed,errors_seen,train_borrow,infer_borrow,ties,
                 simultaneous,blocked,other_progress,held_cycles,cycles,peak,retry,
                 concurrent_retire,blocked_ports,read_holds,refills,fault_mask,fault_on_borrow,stores);
        $finish;
    end
endmodule
