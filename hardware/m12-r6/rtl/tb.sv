`timescale 1ns/10ps
module tb #(parameter N=1);
    localparam C=8*N;
    localparam [31:0] ALL=32'hffffffff >> (32-N), HIGH=32'd1 << (N-1);
    localparam WRITE=0, READ=1, COPY=2, SUM=3, PUSH0=4, PUSH1=5, FENCE=6;
    reg clk=0, reset=1, req_valid=0, rsp_ready=0, req_last=0;
    reg [2:0] req_op;
    reg [31:0] req_mask;
    reg [4:0] req_source;
    reg [11:0] req_addr, req_dest;
    reg [79:0] req_payload;
    wire req_ready, rsp_valid;
    wire [1:0] rsp_code;
    wire [31:0] rsp_data;
    always #5 clk = ~clk;
    m12_fabric #(.ISLANDS(N)) dut (.*);
    integer cycles=0, calls=0, stalled=0, faults=0, partial=0, flushed=0;
    integer dot=0, bf=0, peak_live=0, peak_mac=0, concurrent=0;
    integer pc, nd, nb, live;
    reg [C-1:0] dot_seen=0, bf_seen=0;
    wire [C-1:0] int_issue, fp_issue, active;
    genvar i,j;
    generate for (i=0;i<N;i=i+1) begin: monitor
        for (j=0;j<8;j=j+1) begin: core
            wire fire = dut.island[i].tile.cluster.cores[j].quad.core_issue;
            wire [1:0] op = dut.island[i].tile.cluster.cores[j].quad.core_cmd_op;
            assign int_issue[8*i+j] = fire && op==2;
            assign fp_issue[8*i+j] = fire && op==1;
            assign active[8*i+j] = !(&dut.island[i].tile.cluster.cores[j].quad.cmd_ready);
        end
    end endgenerate

    reg measure=0;
    always @(posedge clk) begin
        cycles=cycles+1;
        if (cycles>15000) $fatal(1,"timeout");
        if (reset && (req_ready !== 0 || rsp_valid !== 0)) $fatal(1,"reset handshake");
        if (rsp_valid && !rsp_ready) stalled=stalled+1;
        if (|dut.admitted && |(dut.pending & ~dut.admitted)) partial=partial+1;
        if (measure) begin
            nd=0; nb=0; live=0;
            for (pc=0;pc<C;pc=pc+1) begin
                nd=nd+int_issue[pc];
                nb=nb+fp_issue[pc];
                live=live+active[pc];
            end
            if (live>peak_live) peak_live=live;
            if (nd+nb>peak_mac) peak_mac=nd+nb;
            if (nd>0 && nb>0) concurrent=concurrent+1;
            dot=dot+nd;
            bf=bf+nb;
            dot_seen=dot_seen | int_issue;
            bf_seen=bf_seen | fp_issue;
        end
    end

    // Drive on falling edges and sample only stable, pre-transfer values.
    task automatic send(input [2:0] op, input [31:0] mask, input [4:0] source,
                        input [11:0] a,d, input [79:0] payload, input last);
        begin
            req_valid=1; req_op=op; req_mask=mask; req_source=source;
            req_addr=a; req_dest=d; req_payload=payload; req_last=last;
            @(posedge clk);
            while (req_ready !== 1) @(posedge clk);
            @(negedge clk);
            req_valid=0;
            req_mask='x; req_op='x; req_source='x; req_payload='x;
            req_last='x; req_addr='x; req_dest='x;
        end
    endtask
    task automatic check(input [1:0] status, input [31:0] expected, input integer hold);
        begin
            while (rsp_valid !== 1) @(negedge clk);
            repeat(hold) begin
                if (rsp_valid !== 1 || req_ready !== 0 || rsp_code !== status ||
                    rsp_data !== expected) $fatal(1,"held reply");
                @(negedge clk);
            end
            if (rsp_code !== status || rsp_data !== expected || req_ready !== 0)
                $fatal(1,"request %0d got %d:%h expected %d:%h",calls,rsp_code,rsp_data,status,expected);
            if (status!=0) faults=faults+1;
            calls=calls+1;
            rsp_ready=1;
            @(negedge clk);
            rsp_ready=0;
            if (rsp_valid !== 0 || req_ready !== 1) $fatal(1,"reply not consumed");
        end
    endtask
    task automatic put(input [31:0] mask, input [11:0] a,input [31:0] data);
        begin send(WRITE,mask,0,a,0,data,0); check(0,0,0); end
    endtask
    task automatic get(input [31:0] mask, input [11:0] a,input [31:0] data);
        begin send(READ,mask,0,a,0,0,0); check(0,data,0); end
    endtask
    task automatic submit(input [2:0] op,input [31:0] mask,input [79:0] desc,input last);
        begin send(op,mask,0,0,0,desc,last); check(0,0,0); end
    endtask
    task automatic flush;
        begin
            reset=1;
            repeat(2) @(negedge clk);
            reset=0;
            flushed=flushed+1;
            @(negedge clk);
            if (rsp_valid !== 0 || req_ready !== 1 || dut.quiet !== ALL[N-1:0] ||
                dut.failed !== 0) $fatal(1,"flush");
        end
    endtask

    function automatic [79:0] descriptor(input [7:0] flags,n,sa,sb, input [11:0] a,b,d);
        descriptor={flags,sb,sa,n,12'd0,d,b,a};
    endfunction
    function automatic [31:0] fp_int(input integer value);
        integer magnitude,ex;
        reg [31:0] norm;
        begin
            magnitude=(value<0) ? -value : value;
            ex=0;
            while ((magnitude>>(ex+1))>0) ex=ex+1;
            norm=magnitude << (23-ex);
            fp_int=value==0 ? 0 : {value[31],8'd127+ex[7:0],norm[22:0]};
        end
    endfunction
    function automatic [31:0] expected_dot(input integer s,c);
        integer k,t;
        begin
            t=0;
            for (k=0;k<8;k=k+1) t=t+(3*c+k-10)*(s+1)-(k-2*c)*3;
            expected_dot=t;
        end
    endfunction

    integer s,c,k,low,high,start,elapsed;
    reg [31:0] sum;
    initial begin
        repeat (3) @(negedge clk);
        reset=0;
        @(negedge clk);
        // Flush a blocked acknowledgement. The committed word must persist.
        send(WRITE,ALL,0,4095,0,32'h87654321,0);
        while (rsp_valid !== 1) @(negedge clk);
        repeat (3) @(negedge clk);
        flush();
        get(HIGH,4095,32'h87654321);
        send(SUM,ALL,0,4095,0,0,0); check(0,32'h87654321*N,5);
        // Input rejection, including bit 31 on reduced configurations.
        send(WRITE,0,0,4095,0,1,0); check(1,0,0);
        send(7,ALL,0,4095,0,1,0); check(1,0,0);
        if (N<32) begin
            send(WRITE,ALL | 32'h80000000,0,4095,0,1,0); check(1,0,0);
            send(COPY,ALL,N,0,4095,0,0); check(1,0,0);
        end
        if (N>1) begin
            send(READ,ALL,0,4095,0,0,0); check(1,0,0);
        end
        get(1,4095,32'h87654321);
        // Fault injection in the actual data array. A bad source must
        // suppress every copy write, even to a different island.
        put(1,0,32'hf00d);
        dut.island[0].tile.cluster.storage.banks[0].u_data.i_SRAM_1P_behavioral_bm_bist.memory[0] = 32'hf00c;
        send(COPY,ALL,0,0,4095,0,0); check(2,0,2);
        get(HIGH,4095,32'h87654321);
        put(1,0,32'hf00d);

        // A barrier on island zero forces partial admission for N>1.
        put(ALL,8,32'h00000102);
        put(ALL,9,32'h00000304);
        submit(PUSH1,1,descriptor(1,6,0,0,8,9,11),1);
        submit(PUSH1,ALL,descriptor(1,1,0,0,8,9,12),0);
        send(FENCE,ALL,0,0,0,0,0); check(0,0,0);
        get(1,11,66); get(HIGH,12,11);
        if (N>1 && partial==0) $fatal(1,"no split admission");
        // Interrupt computing cores and a waiting fence. No stale stores.
        put(ALL,13,909);
        submit(PUSH0,ALL,descriptor(1,64,0,0,8,9,13),0);
        send(FENCE,ALL,0,0,0,0,0);
        repeat(17) @(negedge clk);
        if (rsp_valid !== 0 || dut.quiet !== 0) $fatal(1,"not busy before reset");
        flush();
        get(HIGH,13,909);

        // Parallel matrix-vector checks. Each island has a different signed
        // vector. Every core also consumes a remote BF16 multiplier.
        for (s=0;s<N;s=s+1) put(32'd1<<s,31,32'hfd00+s+1);
        for (c=0;c<8;c=c+1) begin
            for (k=0;k<8;k=k+1) begin
                low=3*c+k-10; high=k-2*c;
                put(ALL,64+8*k+c,{high[7:0],low[7:0]});
            end
            put(ALL,128+c,fp_int(c+1));
        end
        put(HIGH,16,32'hbfc00000); // -1.5
        send(COPY,ALL,N-1,16,17,0,0); check(0,0,0);
        get(1,17,32'hbfc00000);
        start=cycles;
        measure=1;
        for (c=0;c<8;c=c+1) begin
            submit(PUSH1,ALL,descriptor(1,8,8,0,64+c,31,256+c),c==7);
            submit(PUSH0,ALL,descriptor(0,4,0,0,128+c,17,512+c),c==7);
        end
        send(FENCE,ALL,0,0,0,0,0); check(0,0,0);
        measure=0;
        elapsed=cycles-start;
        if (dot_seen !== {C{1'b1}} || bf_seen !== {C{1'b1}} || peak_live != C ||
            dot !== 8*C || bf !== 4*C) $fatal(1,"arithmetic issue coverage");
        for (c=0;c<8;c=c+1) begin
            sum=0;
            for (s=0;s<N;s=s+1) begin
                get(32'd1<<s,256+c,expected_dot(s,c));
                get(32'd1<<s,512+c,fp_int(-6*(c+1)));
                sum=sum+expected_dot(s,c);
            end
            send(SUM,ALL,0,256+c,0,0,0); check(0,sum,c==0 ? 4 : 0);
            $display("COLUMN %0d %08h %08h",c,sum,fp_int(-6*(c+1)));
        end
        send(SUM,HIGH,0,263,0,0,0); check(0,expected_dot(N-1,7),0);
        // An invalid descriptor is admitted, then fails locally. Fence
        // reports the exact failing island and the sentinel remains intact.
        put(ALL,14,12345);
        submit(PUSH0,HIGH,descriptor(0,0,1,1,8,9,14),1);
        send(FENCE,ALL,0,0,0,0,0); check(3,HIGH,0);
        get(HIGH,14,12345);
        if (N>1) begin
            send(FENCE,1,0,0,0,0,0); check(0,0,0);
        end
        flush();
        send(FENCE,ALL,0,0,0,0,0); check(0,0,0);
        $display("PASS islands=%0d cores=%0d calls=%0d faults=%0d stalled=%0d partial=%0d resets=%0d cycles=%0d region=%0d dot2=%0d bf16=%0d peak_live=%0d peak_mac=%0d concurrent=%0d",N,C,calls,faults,stalled,partial,flushed,cycles,elapsed,dot,bf,peak_live,peak_mac,concurrent);
        $finish;
    end
endmodule
