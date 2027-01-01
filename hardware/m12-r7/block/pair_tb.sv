// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/10ps
module pair_tb;
    reg clk=0, reset=1, paired=0, in_valid=0, in_last=0, out_ready=0;
    wire compact=1, overlap=1, stream_down=1;
    reg [31:0] in_data;
    wire in_ready, out_valid, out_last, done, fault;
    wire [31:0] out_data;
    m12_block dut(.*);
    always #5 clk=~clk;
    integer ticks,fd,logfd,job,which,tx,rx,nxt,dx,ix,finish0,finish1,words,prev_stall;
    reg [31:0] memory[0:1151], held;
    integer tag,delayx,hold,mode,loads,dots,swap_at,commit_at,jobs;
    initial begin
        fd=$fopen("pairs.txt","r"); logfd=$fopen("pair-trace.txt","w");
        if (!fd || !logfd || $fscanf(fd,"%d",jobs)!=1) $fatal(1,"open");
        for (job=0;job<jobs;job=job+1) begin
            if ($fscanf(fd,"%d%d%d%d",tag,mode,delayx,hold)!=4) $fatal(1,"header");
            paired=(mode!=0);
            words=(paired ? 1152 : 1088);
            for (ix=0;ix<words;ix=ix+1)
                if ($fscanf(fd,"%h",memory[ix])!=1) $fatal(1,"input");
            reset=1; in_valid=0; out_ready=0;
            repeat(3) @(negedge clk);
            reset=0; ticks=0; tx=0; rx=0; nxt=0; dots=0; loads=0; prev_stall=0;
            swap_at=0; commit_at=0; finish0=0; finish1=0;
            $fdisplay(logfd,"RUN %0d",tag);
            while (!done && !fault) begin
                in_valid=(tx<words) && (tx<1088 || ticks>=delayx);
                in_last=(tx==1087 || tx==1151 || (mode==2 && tx==1102));
                in_data=in_valid ? memory[tx] : 32'hxxxxxxxx;
                out_ready=!hold || (ticks%6>=2);
                @(posedge clk);
                ticks=ticks+1;
                if (ticks>5000) $fatal(1,"timeout");
                if (in_ready && in_valid) tx=tx+1;
                if (dut.wr) begin
                    if (dut.second || dut.addr!==loads[11:0] || dut.data!==memory[loads])
                        $fatal(1,"cold write mismatch");
                    loads=loads+1;
                end
                if (dut.next_wr) begin
                    if (!paired || dut.next_addr!==nxt[11:0] || dut.next_data!==memory[1088+nxt])
                        $fatal(1,"shadow write mismatch");
                    nxt=nxt+1;
                    if (nxt==64) commit_at=ticks;
                end
                if (dut.second && swap_at==0) begin
                    if (nxt!=64 || rx!=64 || !dut.next_loaded) $fatal(1,"early swap");
                    swap_at=ticks;
                end
                if (|dut.engine.dot_fire) begin
                    if (dut.engine.dot_fire!=={256{1'b1}}) $fatal(1,"partial");
                    dots=dots+1;
                end
                if (prev_stall && (out_valid!==1 || out_data!==held)) $fatal(1,"backpressure");
                prev_stall=(out_valid && !out_ready);
                held=out_data;
                if (out_valid && out_ready) begin
                    if (out_last!==((rx%64)==63) || dut.second!==(rx>=64)) $fatal(1,"order");
                    rx=rx+1;
                    if (rx==64) finish0=ticks;
                    if (rx==128) finish1=ticks;
                    $fdisplay(logfd,"DATA %08x",out_data);
                end
                @(negedge clk);
            end
            if (mode==2) begin
                // The first result has started streaming. A fault invalidates the pair.
                if (fault!==1 || done!==0 || rx>=64 || nxt!=14)
                    $fatal(1,"early last not contained, rx=%0d next=%0d",rx,nxt);
                repeat(6) begin
                    @(negedge clk);
                    if (out_valid || in_ready || !fault) $fatal(1,"error not sticky");
                end
            end else if (fault!==0 || done!==1 || loads!=1088 || tx!=words || nxt!=words-1088 ||
                         dots!=(paired?272:136) || rx!=(paired?128:64)) $fatal(1,"pair counts");
            $fdisplay(logfd,"END %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                       ticks,tx,rx,finish0,finish1,commit_at,swap_at,dots,fault);
            $fflush(logfd);
            $display("job=%0d ticks=%0d in=%0d out=%0d end0=%0d commit=%0d swap=%0d fault=%0d",
                     job,ticks,tx,rx,finish0,commit_at,swap_at,fault);
            $fflush();
        end
        $fclose(fd); $fclose(logfd);
        $finish;
    end
endmodule
