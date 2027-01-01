// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/10ps
module tb #(parameter PARALLEL=1);
    reg clk=0, reset=1, overlap, in_valid=0, in_last=0, out_ready=0;
    reg [31:0] in_data;
    wire in_ready,out_valid,out_last,done,fault;
    wire [31:0] out_data;
    m12_transformer #(.PARALLEL(PARALLEL)) dut(.*);
    always #5 clk=~clk;
    reg [31:0] stimulus[0:1087];
    integer fd,logfd,job,jobs,mode,i,ticks,sent,got,dots,stall,prev_phase;
    integer in_hold,out_hold;
    reg [31:0] held,pa,pb,pd;
    reg held_last;
    initial begin
        fd=$fopen("inputs.txt","r"); logfd=$fopen("trace.txt","w");
        if(!fd || !logfd || $fscanf(fd,"%d",jobs)!=1) $fatal(1,"input files");
        for(job=0;job<jobs;job=job+1) begin
            if($fscanf(fd,"%d",mode)!=1) $fatal(1,"header");
            for(i=0;i<1088;i=i+1)
                if($fscanf(fd,"%h",stimulus[i])!=1) $fatal(1,"payload");
            reset=1; overlap=mode!=0; in_valid=0; out_ready=0;
            repeat(3) @(negedge clk);
            reset=0; sent=0; got=0; ticks=0; dots=0; stall=0;
            in_hold=0; out_hold=0; pa=0; pb=0; pd=0; prev_phase=-1;
            $fdisplay(logfd,"BEGIN %0d %0d",job,mode);
            while(!done && !fault) begin
                in_valid=(sent<1088 && (in_hold || mode!=2 || ticks%7!=2));
                in_data=in_valid ? stimulus[sent] : 32'hxxxxxxxx;
                in_last=(sent==1087 || (mode==3 && sent==630));
                out_ready=(mode!=2 || ticks%5>=2);
                @(posedge clk);
                ticks=ticks+1;
                if(ticks>11000) $fatal(1,"timeout p=%d s=%d",dut.phase,dut.state);
                in_hold=in_valid && !in_ready;
                if(in_valid && in_ready) sent=sent+1;
                if(out_hold && (out_valid!==1 || out_data!==held || out_last!==held_last))
                    $fatal(1,"output changed under stall");
                out_hold=out_valid && !out_ready;
                held=out_data;held_last=out_last;
                if(out_hold) stall=stall+1;
                if(out_valid && out_ready) begin
                    if(out_last!==(got==63)) $fatal(1,"end marker");
                    $fdisplay(logfd,"OUT %08x",out_data);
                    got=got+1;
                end
                if(dut.phase!=prev_phase) begin
                    $fdisplay(logfd,"PH %0d %0d",dut.phase,ticks);
                    prev_phase=dut.phase;
                end
                if(!dut.halt) begin
                    if(dut.rsp_a!==pa || dut.rsp_b!==pb || dut.rsp_d!==pd)
                        $fatal(1,"response owner mismatch");
                    pa=dut.grant_a; pb=dut.grant_b; pd=dut.grant_d;
                    if(((pa&pb)|(pa&pd)|(pb&pd))!==0) $fatal(1,"multiple grants");
                    if((pa|pb|pd)!==(dut.req_a|dut.req_b|dut.req_d)) $fatal(1,"missed grants");
                    if(|dut.engine.dot_fire) begin
                        if(dut.engine.dot_fire!=={256{1'b1}} || dut.state!=2)
                            $fatal(1,"partial vector");
                        dots=dots+1;
                    end
                    if(|(pa|pb|pd))
                        $fdisplay(logfd,"BUS %0d %0d %0d %0d %0d %08x %08x %08x %08x %08x %08x",
                                  ticks,dut.writing,dut.addr_a,dut.addr_b,dut.addr_d,
                                  dut.req_a,dut.req_b,dut.req_d,pa,pb,pd);
                    for(i=0;i<32;i=i+1) begin
                        if(pd[i]) $fdisplay(logfd,"D %0d %04x",i,dut.data_d[16*i+:16]);
                        if(pa[i] && dut.writing) $fdisplay(logfd,"W %0d %08x",i,dut.wr_data[32*i+:32]);
                        if((dut.rsp_a[i] && ((dut.state==0 && dut.sent_a[i]) || dut.state==1)) || dut.rsp_b[i])
                            $fdisplay(logfd,"R %0d %08x",i,dut.rd[32*i+:32]);
                    end
                end
                @(negedge clk);
            end
            if(mode==3) begin
                if(fault!==1 || done!==0 || got!=0 || sent!=631) $fatal(1,"fault containment");
                repeat(6) begin
                    @(negedge clk);
                    if(fault!==1 || out_valid || in_ready) $fatal(1,"sticky fault");
                end
            end else if(done!==1 || fault!==0 || got!=64 || sent!=1088 || dots!=136 ||
                        dut.committed!==1088) $fatal(1,"job counts");
            $fdisplay(logfd,"END %0d %0d %0d %0d %0d %0d",ticks,sent,got,dots,stall,fault);
            $fflush(logfd);
            $display("frame=%0d mode=%0d cycles=%0d dots=%0d stalls=%0d fault=%0d",
                     job,mode,ticks,dots,stall,fault);
            $fflush();
        end
        $fclose(logfd); $fclose(fd);
        $finish;
    end
endmodule
