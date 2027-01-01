// Directed dual-stream test against the complete four-core SRAM cluster.
module tb_dispatch;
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
    m12_dispatch dut (.*);

    // Independent one-entry scoreboards. D bit 7 identifies the source
    // stream in this test, even when a borrowed context returns an error.
    reg [79:0] entry [0:1];
    reg [1:0] full, fenced, errors, stalled;
    reg [159:0] previous_data;
    reg [1:0] previous_last;
    reg [15:0] owned, source, invalid;
    integer waiting [0:1];
    integer issued [0:1];
    integer cycles=0, train_borrow=0, infer_borrow=0, ties=0, blocked=0;
    integer accepted=0, completed=0, simultaneous=0, train_count=0, infer_count=0;
    integer held_cycles=0, other_progress=0, flushed=0, errors_seen=0;
    integer i, s, available, expected, winner;
    reg [79:0] packet;
    reg next_winner;
    always @(posedge clk) begin
        cycles=cycles+1;
        if (cycles>12000) $fatal(1,"DISPATCH: timeout");
        if (reset) begin
            if ({in_ready,dut.cmd_valid} !== 18'd0) $fatal(1,"DISPATCH: reset transfer");
            full=0; fenced=0; errors=0; owned=0; stalled=0; next_winner=0;
            waiting[0]=0; waiting[1]=0;
        end else begin
            if (failed !== errors) $fatal(1,"DISPATCH: sticky status");
            if (idle !== {waiting[1]==0,waiting[0]==0}) $fatal(1,"DISPATCH: idle accounting");
            if ((dut.cmd_valid & ~dut.cmd_ready) !== 0) $fatal(1,"DISPATCH: invalid grant");
            if (dut.cmd_ready !== ~owned) $fatal(1,"DISPATCH: ownership drift");
            available=$countones(dut.cmd_ready);
            expected=$countones(full);
            if (expected>available) expected=available;
            if ($countones(dut.cmd_valid)!=expected) $fatal(1,"DISPATCH: unused capacity");
            if (expected==2) simultaneous=simultaneous+1;
            issued[0]=0; issued[1]=0; winner=-1;
            for (i=0;i<16;i=i+1) if (dut.cmd_valid[i]) begin
                packet=dut.cmd_data[80*i+:80];
                s=packet[31];
                if (!full[s] || packet !== entry[s] || issued[s])
                    $fatal(1,"DISPATCH: packet lost or reordered");
                if (s==0 && i%4==3) train_borrow=train_borrow+1;
                if (s==1 && i%4!=3) infer_borrow=infer_borrow+1;
                if (s==0 && train_count<4 && i!=4*train_count)
                    $fatal(1,"DISPATCH: training round robin");
                if (s==1 && infer_count<4 && i!=4*infer_count+3)
                    $fatal(1,"DISPATCH: inference round robin");
                if (s==0) train_count=train_count+1;
                else infer_count=infer_count+1;
                issued[s]=1; winner=s;
                owned[i]=1; source[i]=s; invalid[i]=packet[55:48]==0;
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
                    full[s]=1; fenced[s]=in_last[s];
                    entry[s]=in_data[80*s+:80];
                    waiting[s]=waiting[s]+1; accepted=accepted+1;
                end
            end
            stalled=in_valid & ~in_ready;
            if (|stalled) held_cycles=held_cycles+1;
            previous_last=in_last; previous_data=in_data;
            for (i=0;i<16;i=i+1) if (dut.done_valid[i]) begin
                if (!owned[i] || dut.done_code[4*i+:4] !== {3'd0,invalid[i]})
                    $fatal(1,"DISPATCH: completion mismatch");
                s=source[i]; owned[i]=0; completed=completed+1;
                if (invalid[i]) begin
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
            aa=stream ? 2 : 0; bb=aa+1; dd=512+128*stream+dest;
            f=stream; terms=n;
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
            host_req_addr=addr; host_req_valid=1; host_req_write=wr; host_req_wdata=word;
            do @(posedge clk); while (!host_req_ready);
            @(negedge clk);
            host_req_valid=0;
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
        burst(0,16,16,4);
        drain();
        burst(1,16,16,4);
        drain();
        fork
            burst(0,32,28,4);
            burst(1,32,28,4);
        join
        drain();
        for (k=0;k<28;k=k+1) begin
            host(0,544+k,32'h41000000);
            host(0,672+k,28);
        end
        // Fifth inference command borrows a training lane. Its failure must
        // stay attached to stream one through the following successful stage.
        for (k=0;k<4;k=k+1) send(1,64+k,8,0);
        send(1,68,0,1);
        send(1,69,1,1);
        drain();
        if (failed !== 2) $fatal(1,"DISPATCH: borrowed failure");
        send(0,64,0,1);
        drain();
        if (failed !== 3) $fatal(1,"DISPATCH: training failure");
        // Both admission buffers are now full behind sixteen long descriptors.
        fork
            burst(0,80,9,16);
            burst(1,80,9,16);
        join
        if (idle!==0 || full!==3 || owned!==16'hffff) $fatal(1,"DISPATCH: flush setup");
        flushed=waiting[0]+waiting[1];
        reset=1;
        repeat (2) @(negedge clk);
        reset=0;
        repeat (12) @(negedge clk);
        if (idle!==3 || failed!==0) $fatal(1,"DISPATCH: reset residue");
        fork
            send(0,96,1,1);
            send(1,96,1,1);
        join
        drain();
        host(0,608,32'h40000000); host(0,736,7);
        if (completed+flushed!=accepted || !blocked || !other_progress ||
            !train_borrow || !infer_borrow || ties<2 || !simultaneous || errors_seen!=2)
            $fatal(1,"DISPATCH: coverage");
        $display("PASS accepted=%0d completed=%0d flushed=%0d errors=%0d train_borrow=%0d infer_borrow=%0d ties=%0d dual=%0d barrier_stalls=%0d other_progress=%0d held_cycles=%0d cycles=%0d",
                 accepted,completed,flushed,errors_seen,train_borrow,infer_borrow,ties,
                 simultaneous,blocked,other_progress,held_cycles,cycles);
        $finish;
    end
endmodule
