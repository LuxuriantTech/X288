// Directed checks with an independent, variable-latency, one-entry memory.
module tb_quad;
    reg clk=0, reset=1;
    always #5 clk = !clk;
    reg [3:0] cmd_valid=0, done_ready=0;
    reg [319:0] cmd_data;
    wire [3:0] cmd_ready, done_valid;
    wire [15:0] done_code;
    wire req_valid, req_write, rsp_ready;
    wire [11:0] req_addr;
    wire [31:0] req_wdata;
    reg [31:0] mem [0:4095];
    reg [31:0] rsp_rdata;
    reg rsp_error;
    reg pending=0, blocked=0, writing;
    reg [11:0] fault_addr, accepted_addr;
    reg fault=0, fault_write=0;
    integer delay_left, cycles=0, reads=0, writes=0, refills=0, stalls=0, delayed=0;
    integer groups=0, checked=0, resets=0;
    wire req_ready = !reset && !blocked && cycles%7 != 2 && cycles%7 != 3;
    wire rsp_valid = !reset && pending && delay_left==0;
    m12_quad dut (.*);

    reg held=0;
    reg [44:0] previous;
    reg [3:0] held_done=0;
    reg [15:0] previous_code;
    integer j;
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (cycles > 12000) $fatal(1,"QUAD: timeout group %0d",groups);
        if (reset) begin
            if ({cmd_ready,done_valid,req_valid,rsp_ready} !== 10'b0)
                $fatal(1,"QUAD: transfers during reset");
            pending <= 0;
            held <= 0;
            held_done <= 0;
        end else begin
            if (held && {req_valid,req_write,req_addr,req_wdata} !== {1'b1,previous})
                $fatal(1,"QUAD: stalled request changed");
            held <= req_valid && !req_ready;
            previous <= {req_write,req_addr,req_wdata};
            for (j=0;j<4;j=j+1) begin
                if (held_done[j] && {done_valid[j],done_code[4*j+:4]} !==
                                    {1'b1,previous_code[4*j+:4]})
                    $fatal(1,"QUAD: stalled completion changed");
                if (cmd_ready[j] && done_valid[j]) $fatal(1,"QUAD: lane reused early");
                if (pending && writing && accepted_addr==100+j && done_valid[j])
                    $fatal(1,"QUAD: done before store reply");
            end
            held_done <= done_valid & ~done_ready;
            previous_code <= done_code;
            if (pending && !rsp_valid) begin
                delay_left <= delay_left-1;
                delayed <= delayed+1;
            end
            if (rsp_valid && rsp_ready) pending <= 0;
            if (req_valid && !req_ready) stalls <= stalls+1;
            if (req_valid && req_ready) begin
                if (groups<=2) $fatal(1,"QUAD: invalid descriptor issued memory request");
                if (pending && !(rsp_valid && rsp_ready)) $fatal(1,"QUAD: port overrun");
                if (pending) refills <= refills+1;
                pending <= 1;
                writing <= req_write;
                accepted_addr <= req_addr;
                delay_left <= cycles%3;
                rsp_error <= fault && req_addr==fault_addr && req_write==fault_write;
                rsp_rdata <= req_write ? 0 : mem[req_addr];
                if (req_write) begin
                    if (req_addr < 100 || req_addr > 103) $fatal(1,"QUAD: stray store");
                    writes <= writes+1;
                    mem[req_addr] <= req_wdata;
                end else begin
                    if (^mem[req_addr] === 1'bx) $fatal(1,"QUAD: uninitialized read %d",req_addr);
                    reads <= reads+1;
                end
            end
        end
    end

    // Arguments follow stream order, with destination fixed by context.
    task desc(input integer lane, input [11:0] a,b, input [7:0] n,sa,sb,fl,
              input [11:0] gate_addr);
        reg [11:0] dest;
        begin
            dest = 100+lane;
            cmd_data[80*lane+:80] = {fl,sb,sa,n,gate_addr,dest,b,a};
        end
    endtask
    task launch(input [3:0] mask);
        begin
            if (cmd_ready !== 4'hf) $fatal(1,"QUAD: idle slots missing");
            cmd_valid=mask;
            @(negedge clk);
            cmd_valid=0;
            cmd_data='x;
            if ((cmd_ready & mask) !== 0) $fatal(1,"QUAD: descriptor dropped");
        end
    endtask
    task batch(input [15:0] codes, input integer nr,nw,
               input [31:0] d0,d1,d2,d3);
        integer r0,w0;
        begin
            groups=groups+1;
            r0=reads;
            w0=writes;
            launch(4'hf);
            while (done_valid !== 4'hf) @(negedge clk);
            repeat (3) @(negedge clk);
            if (done_code !== codes) $fatal(1,"QUAD: group %d codes %h expected %h",groups,done_code,codes);
            if ({mem[103],mem[102],mem[101],mem[100]} !== {d3,d2,d1,d0})
                $fatal(1,"QUAD: group %d data %h %h %h %h",groups,mem[100],mem[101],mem[102],mem[103]);
            if (pending || reads-r0 != nr || writes-w0 != nw)
                $fatal(1,"QUAD: group %d traffic %d %d",groups,reads-r0,writes-w0);
            done_ready=4'ha;
            @(negedge clk);
            if ({done_valid,cmd_ready} !== 8'h5a) $fatal(1,"QUAD: partial pop");
            done_ready=4'h5;
            @(negedge clk);
            done_ready=0;
            checked=checked+4;
        end
    endtask
    task flush;
        begin
            reset=1;
            @(negedge clk);
            reset=0;
            blocked=0;
            repeat (8) begin
                @(negedge clk);
                if ({cmd_ready,done_valid,req_valid} !== 9'h1e0)
                    $fatal(1,"QUAD: stale work after reset");
            end
            resets=resets+1;
        end
    endtask
    localparam ONE=32'h3f800000, TWO=32'h40000000, NEG=32'hbf800000,
               NZ=32'h80000000, BAD=32'h7f800000, KEEP=32'h4a000001;
    initial begin
        mem[0]=ONE; mem[1]=TWO; mem[2]=NEG; mem[3]=0; mem[4]=NZ;
        mem[5]=32'h3f808000; mem[6]=32'h3f818000; mem[7]=32'h3f808001;
        mem[8]=32'h7fc0fffe; mem[9]=32'hffff0304;
        mem[10]=32'h007fffff; mem[11]=BAD; mem[12]=32'h7f7f8000;
        mem[13]=32'h7f7f0000; mem[14]=32'h00800000;
        mem[15]=32'h3f000000; mem[16]=32'h7fc01234; mem[17]=32'h00000001;
        mem[18]=32'h00008080; mem[19]=32'h7f7fffff;
        mem[3840]=TWO; mem[4095]=ONE;
        mem[100]=KEEP; mem[101]=KEEP; mem[102]=KEEP; mem[103]=KEEP;
        repeat (2) @(negedge clk);
        reset=0;
        @(negedge clk);

        // Invalid spans include a carry beyond 16 bits and a B-only overflow.
        desc(0,0,0,0,0,0,0,0);
        desc(1,0,0,1,0,0,8'h20,0);
        desc(2,4095,0,255,255,0,0,0);
        desc(3,0,4095,2,0,1,0,0);
        batch(16'h1111,0,0,KEEP,KEEP,KEEP,KEEP);
        desc(0,0,0,1,0,0,5,0);
        desc(1,0,0,1,0,0,9,0);
        desc(2,0,0,1,0,0,17,0);
        desc(3,4095,0,2,1,0,1,0);
        batch(16'h1111,0,0,KEEP,KEEP,KEEP,KEEP);

        // BF16 even tie, odd tie, above half. Both bytes of the signed DOT2
        // are negative in A. The upper halves contain nonfinite FP patterns.
        desc(0,5,0,1,0,0,0,0);
        desc(1,0,6,1,0,0,0,0);
        desc(2,7,0,1,0,0,4,0);
        desc(3,8,9,1,0,0,1,0);
        batch(0,8,4,ONE,32'h3f820000,32'hbf810000,32'hfffffff5);

        // Full-width FP seed, negative ReLU, -0 gate and positive gate.
        mem[100]=32'h3f800002;
        desc(0,0,0,1,0,0,2,0);
        desc(1,2,0,1,0,0,8,0);
        desc(2,1,0,1,0,0,16,4);
        desc(3,3840,0,2,255,0,16,19);
        batch(0,13,4,32'h40000001,0,0,32'h40400000);

        // Signed zeros, inexact accumulation, seeded DOT2 wrapping, max n.
        mem[100]=NZ; mem[101]=ONE; mem[102]=32'hfffffff0;
        desc(0,4,0,1,0,0,10,0);
        desc(1,14,0,1,0,0,2,0);
        desc(2,18,18,255,0,0,3,0);
        desc(3,0,0,2,1,2,0,0);
        batch(0,521,4,0,ONE,32'h007f7ff0,NEG);

        // Reject FP32 subnormals, infinities, NaNs, BF16 conversion overflow.
        desc(0,10,0,1,0,0,0,0);
        desc(1,0,11,1,0,0,0,0);
        desc(2,12,0,1,0,0,0,0);
        desc(3,0,16,1,0,0,0,0);
        batch(16'h2222,6,0,0,ONE,32'h007f7ff0,NEG);
        // Reject a bad seed or gate, plus R3 overflow and underflow.
        mem[100]=32'h1;
        desc(0,0,0,1,0,0,2,0);
        desc(1,0,0,1,0,0,16,17);
        desc(2,13,1,1,0,0,0,0);
        desc(3,14,15,1,0,0,0,0);
        batch(16'h2222,8,0,1,ONE,32'h007f7ff0,NEG);

        // An errored read takes precedence over its invalid payload.
        fault=1; fault_addr=11;
        desc(0,11,0,1,0,0,0,0);
        desc(1,0,11,1,0,0,0,0);
        desc(2,0,0,1,0,0,16,11);
        desc(3,1,1,1,0,0,0,0);
        batch(16'h0333,8,1,1,ONE,32'h007f7ff0,32'h40800000);
        fault_addr=100;
        desc(0,0,0,1,0,0,2,0);
        desc(1,0,0,1,0,0,16,3);
        desc(2,0,0,1,0,0,16,2);
        desc(3,0,0,1,0,0,24,0);
        batch(16'h0003,10,3,1,0,0,ONE);
        // The write has committed when a faulty acknowledgement arrives.
        fault_write=1;
        desc(0,1,0,1,0,0,0,0);
        desc(1,0,0,1,0,0,0,0);
        desc(2,0,0,1,0,0,0,0);
        desc(3,0,0,1,0,0,0,0);
        batch(16'h0003,8,4,TWO,ONE,ONE,ONE);
        fault=0;

        // Flush a blocked request, an in-flight reply, a core operation,
        // a committed write and an unconsumed completion, then run again.
        blocked=1;
        desc(0,0,0,1,0,0,2,0);
        launch(1);
        while (!req_valid) @(negedge clk);
        repeat (3) @(negedge clk);
        flush();
        desc(0,0,0,1,0,0,2,0);
        launch(1);
        while (!pending) @(negedge clk);
        flush();
        desc(0,0,0,1,0,0,0,0);
        launch(1);
        while (!(dut.core_cmd_valid && dut.core_cmd_ready)) @(negedge clk);
        @(negedge clk);
        flush();
        desc(0,0,0,1,0,0,0,0);
        launch(1);
        while (!(pending && writing)) @(negedge clk);
        flush();
        if (mem[100] !== ONE) $fatal(1,"QUAD: committed write lost");
        desc(0,0,0,0,0,0,0,0);
        launch(1);
        while (!done_valid[0]) @(negedge clk);
        flush();
        desc(0,2,0,1,0,0,0,0);
        desc(1,0,0,1,0,0,0,0);
        desc(2,0,0,1,0,0,0,0);
        desc(3,0,0,1,0,0,0,0);
        batch(0,8,4,NEG,ONE,ONE,ONE);
        if (!refills || !stalls || !delayed) $fatal(1,"QUAD: incomplete stress coverage");
        $display("PASS descriptors=%0d resets=%0d reads=%0d writes=%0d stalls=%0d delayed=%0d refills=%0d cycles=%0d",
                 checked,resets,reads,writes,stalls,delayed,refills,cycles);
        $finish;
    end
endmodule
