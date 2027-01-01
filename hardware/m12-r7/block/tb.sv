// SPDX-License-Identifier: Apache-2.0
// The only input fixture is the serialized frame. Compare traces outside vvp.
`timescale 1ns/10ps
module tb;
    reg clk=0, reset=1, compact=0, overlap=0, stream_down=0;
    reg in_valid=0, in_last=0, out_ready=0;
    reg [31:0] in_data;
    wire in_ready, out_valid, out_last, done, fault;
    wire [31:0] out_data;
    wire paired=0;
    m12_block dut(.*);
    always #5 clk=~clk;

    wire [255:0] accepted, wiped;
    genvar g,j;
    generate for (g=0;g<32;g=g+1) begin: observer
        for (j=0;j<8;j=j+1) begin: tap
            wire fire=dut.engine.island[g].lane[j].core.accept;
            wire [1:0] opcode=dut.engine.island[g].lane[j].core.cmd_op;
            assign accepted[g*8+j]=fire && opcode==2;
            assign wiped[g*8+j]=fire && opcode==0;
        end
    end endgenerate

    integer inp,logfd,mode,frame,n,words,idx,sent,got,ticks,final_in,final_store;
    integer dots,loads,vectors,during,compute,blocked,with_write,nde,stalled,per_phase[0:14];
    reg [31:0] frame_words[0:2111],prev;
    reg [255:0] live;
    reg stall;
    integer f;
    task automatic dump;
        integer i;
        begin
            $fwrite(logfd,"n1");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.n1[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"q");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.q[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"k");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.k[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"v");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.v[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"scores");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.scores[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"prob");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.prob[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"ctx");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.ctx[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"proj");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.proj[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"r1");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.r1[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"n2");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.n2[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"up");
            for (i=0;i<512;i=i+1) $fwrite(logfd," %0d",$signed(dut.up[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"act");
            for (i=0;i<512;i=i+1) $fwrite(logfd," %0d",$signed(dut.act[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"down");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.down[i]));
            $fdisplay(logfd,"");
            $fwrite(logfd,"y");
            for (i=0;i<256;i=i+1) $fwrite(logfd," %0d",$signed(dut.y[i]));
            $fdisplay(logfd,"");
        end
    endtask
    initial begin
        inp=$fopen("frames.txt","r"); logfd=$fopen("trace.txt","w");
        if (!inp || !logfd) $fatal(1,"open");
        if ($fscanf(inp,"%d",n)!=1) $fatal(1,"header");
        for (frame=0;frame<n;frame=frame+1) begin
            if ($fscanf(inp,"%d%d",mode,words)!=2) $fatal(1,"metadata");
            compact=mode & 1; overlap=(mode>>1)&1; stream_down=(mode>>4)&1;
            if (words!=(compact?1088:2112)) $fatal(1,"frame size");
            for (idx=0;idx<words;idx=idx+1)
                if ($fscanf(inp,"%h",frame_words[idx])!=1) $fatal(1,"missing word");
            reset=1; in_valid=0; out_ready=0;
            repeat (3) @(negedge clk);
            reset=0; ticks=0; sent=0; got=0; dots=0; loads=0; vectors=0;
            live=0; during=0; compute=0; blocked=0; with_write=0; stalled=0;
            final_in=0; final_store=0; nde=0; stall=0;
            for (f=0;f<15;f=f+1) per_phase[f]=0;
            $fdisplay(logfd,"FRAME %0d %0d",frame,mode);
            while (!done && !fault) begin
                // Mode bit 2 inserts independent source and sink stalls.
                // Mode bit 3 reproduces a five-clock issue cadence.
                in_valid=(sent<words) && (!(mode & 4) || ticks%7!=2) &&
                         (!(mode & 8) || ticks%5==0);
                if (in_valid) begin
                    in_data=frame_words[sent]; in_last=(sent==words-1);
                end else begin in_data=32'hxxxxxxxx; in_last=0; end
                out_ready=!(mode & 4) || (ticks%5>=2);
                @(posedge clk);
                ticks=ticks+1;
                if (ticks>16000) $fatal(1,"timeout in phase %0d",dut.phase);
                if (in_valid && in_ready) begin
                    sent=sent+1;
                    if (sent==words) final_in=ticks;
                end
                if (dut.wr) begin
                    if (dut.addr!==nde[11:0] || dut.data!==frame_words[nde]) $fatal(1,"commit");
                    nde=nde+1;
                    if (nde==words) final_store=ticks;
                end
                if (dut.phase<15) begin
                    if (dut.can_run) begin
                        compute=compute+1; per_phase[dut.phase]=per_phase[dut.phase]+1;
                        if (!dut.loaded) during=during+1;
                        if (dut.wr) with_write=with_write+1;
                    end else blocked=blocked+1;
                end
                if (accepted!==dut.engine.dot_fire) $fatal(1,"tap mismatch");
                if (accepted!==0) begin
                    if (accepted!=={256{1'b1}} || dut.phase>=15 || !dut.can_run)
                        $fatal(1,"partial issue");
                    dots=dots+1; live=live|accepted;
                end
                if (wiped!==0) begin
                    if (wiped!=={256{1'b1}}) $fatal(1,"partial clear");
                    loads=loads+1;
                end
                if (dut.vector_valid) vectors=vectors+1;
                if (stall && (out_valid!==1 || prev!==out_data)) $fatal(1,"unstable");
                stall=out_valid && !out_ready;
                if (stall) begin stalled=stalled+1; prev=out_data; end
                if (out_valid && out_ready) begin
                    if (!dut.loaded || got>=64 || out_last!==(got==63)) $fatal(1,"output protocol");
                    $fdisplay(logfd,"OUT %08x",out_data); got=got+1;
                end
                @(negedge clk);
            end
            if (fault!==0 || done!==1 || live!=={256{1'b1}} || sent!=words || nde!=words ||
                got!=64 || dots!=136 || loads!=9 || vectors!=9 || ticks!=blocked+compute+got+stalled)
                $fatal(1,"frame %0d fault=%d sent=%d write=%d got=%d beats=%d clears=%d vectors=%d",
                       frame,fault,sent,nde,got,dots,loads,vectors);
            dump();
            $fdisplay(logfd,"COUNTS %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                ticks,final_in,final_store,compute,blocked,during,with_write,stalled,dots,loads,vectors);
            $fwrite(logfd,"PHASE");
            for (f=0;f<15;f=f+1) $fwrite(logfd," %0d",per_phase[f]);
            $fdisplay(logfd,""); $fflush(logfd);
            $display("frame=%0d mode=%0d total=%0d pairs=%0d writes=%0d",frame,mode,ticks,dots,nde);
            $fflush();
        end
        $fclose(inp); $fclose(logfd);
        $finish;
    end
endmodule
