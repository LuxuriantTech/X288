`timescale 1ns/10ps
// An external descriptor driver. It cannot see the golden outputs.
// All operands, gradients, activations and updates use the real SRAM port.
module tb_run #(parameter HASH=0, CORES=8);
    reg clk=0, reset=1;
    reg [1:0] in_valid=0, in_last=0;
    reg [159:0] in_data=0;
    wire [1:0] in_ready, idle, failed;
    integer sent[0:1];
`ifndef MAPPED
    wire [4*CORES-1:0] cmd_valid=dut.cmd_valid, cmd_ready=dut.cmd_ready;
    wire [320*CORES-1:0] cmd_data=dut.cmd_data;
    wire [4*CORES-1:0] done_valid=dut.done_valid;
    wire [16*CORES-1:0] done_code=dut.done_code;
`endif
    reg host_req_valid=0, host_req_write=0, host_rsp_ready=0;
    reg [11:0] host_req_addr=0;
    reg [31:0] host_req_wdata=0;
    wire host_req_ready,host_rsp_valid,host_rsp_error;
    wire [31:0] host_rsp_rdata;


`ifdef MAPPED
    m12_dispatch dut (
`else
    m12_dispatch #(.CORES(CORES), .XOR_BANK(HASH)) dut (
`endif
        .clk(clk), .reset(reset), .in_data(in_data), .in_last(in_last),
        .in_valid(in_valid), .in_ready(in_ready), .idle(idle), .failed(failed),
        .host_req_valid(host_req_valid),.host_req_ready(host_req_ready),.host_req_write(host_req_write),
        .host_req_addr(host_req_addr),.host_req_wdata(host_req_wdata),.host_rsp_valid(host_rsp_valid),
        .host_rsp_ready(host_rsp_ready),.host_rsp_error(host_rsp_error),.host_rsp_rdata(host_rsp_rdata));

    task tick;
        begin #2;clk=1;#4;clk=0;#4;end
    endtask
    integer fi, fo, i, j, cycle, mode, ninit, ntrain, ninfer, nout;
    reg [79:0] job[0:32767];
    integer last[0:32767];
    integer next_job[0:1], limit[0:1], active[0:1];
    integer live[0:4*CORES-1];
    integer s, addr;
    reg [31:0] data;
    task host;
        input wr;
        input [11:0] a;
        input [31:0] v;
        begin
            host_req_valid=1;host_req_addr=a;host_req_wdata=v;host_req_write=wr;#2;
            if(host_req_ready!==1) $fatal(1,"host bad grant");
            tick();
            host_req_valid=0;host_rsp_ready=1;#2;
            if(host_rsp_valid!==1 || host_rsp_error!==0) $fatal(1,"host bad reply");
            if(!wr) $fdisplay(fo,"H %0d %08x",a,host_rsp_rdata);
            else if(host_rsp_rdata!==0) $fatal(1,"host write reply");
            tick();host_rsp_ready=0;
        end
    endtask

`ifndef MAPPED
    wire [2*CORES-1:0] issuer, operation, requester;
    wire [CORES-1:0] issue;
    genvar u;
    generate for(u=0;u<CORES;u=u+1) begin: taps
        assign issuer[u*2+:2]=dut.cluster.cores[u].quad.core_cmd_id;
        assign operation[u*2+:2]=dut.cluster.cores[u].quad.core_cmd_op;
        assign requester[u*2+:2]=dut.cluster.cores[u].quad.mem_id;
        assign issue[u]=dut.cluster.cores[u].quad.core_cmd_valid && dut.cluster.cores[u].quad.core_cmd_ready;
    end endgenerate
`endif
    initial begin
        if (!$value$plusargs("MODE=%d",mode)) mode=6;
        if(mode!=2 && mode!=6) $fatal(1,"unknown schedule");
        fi=$fopen("drive.txt","r");fo=$fopen("trace.txt","w");
        if(!fi || !fo) $fatal(1,"missing input or log");
        if($fscanf(fi,"%d %d %d %d",ninit,ntrain,ninfer,nout)!=4 ||
           ntrain+ninfer>32768) $fatal(1,"bad header");
        repeat(3) tick();
        reset=0;
        for(i=0;i<ninit;i=i+1)begin
            if($fscanf(fi,"%d %h",addr,data)!=2) $fatal(1,"image");
            host(1,addr,data);
        end
        for(i=0;i<ntrain+ninfer;i=i+1)
            if($fscanf(fi,"%h %d",job[i],last[i])!=2) $fatal(1,"descriptor");
        next_job[0]=0;next_job[1]=ntrain;
        limit[0]=ntrain;limit[1]=ntrain+ninfer;
        for(i=0;i<4*CORES;i=i+1) live[i]=-1;
        active[0]=0;active[1]=0;
        cycle=0;
        sent[0]=0;sent[1]=ntrain;
        while(next_job[0]<limit[0] || next_job[1]<limit[1] || idle!==3) begin
            if(cycle>=500000) $fatal(1,"progress bound");
            in_valid=0;
            for(s=0;s<2;s=s+1) if(next_job[s]<limit[s] &&
                (s==0 || mode==6 || (next_job[0]==limit[0] && idle[0]))) begin
                in_valid[s]=1;
                in_data[80*s+:80]=job[next_job[s]];
                in_last[s]=last[next_job[s]];
            end
            #3;
            if(failed!==0 || (^in_ready)===1'bx) $fatal(1,"hardware input or job error");
`ifndef MAPPED
            for(i=0;i<4*CORES;i=i+1) if(cmd_valid[i]) begin
                s=dut.infer_grant[i];
                if(live[i]>=0 || sent[s]>=next_job[s] || cmd_data[i*80+:80]!==job[sent[s]])
                    $fatal(1,"lost or corrupted buffered descriptor");
                live[i]=sent[s];sent[s]=sent[s]+1;active[s]=active[s]+1;
            end
`endif
            for(s=0;s<2;s=s+1) if(in_valid[s] && in_ready[s])next_job[s]=next_job[s]+1;
`ifndef MAPPED
            if((cmd_valid & cmd_ready)!==cmd_valid) $fatal(1,"slot still busy");
            if((^done_valid)===1'bx) $fatal(1,"unknown completion");
            for(i=0;i<4*CORES;i=i+1) if(cmd_valid[i]) $fdisplay(fo,"C %0d %0d %0d",cycle,i,live[i]);
            if ((^issue)===1'bx || (^dut.cluster.req_valid)===1'bx) $fatal(1,"unknown handshake");
            for(i=0;i<CORES;i=i+1) begin
                if(issue[i]) $fdisplay(fo,"A %0d %0d %0d",cycle,4*i+issuer[i*2+:2],operation[i*2+:2]);
                if(dut.cluster.req_valid[i])begin
                    j=4*i+requester[i*2+:2];
                    if (dut.cluster.req_ready[i]===0)
                        $fdisplay(fo,"S %0d %0d %0d",cycle,j,dut.cluster.req_addr[12*i+:12]);
                    else if (dut.cluster.req_ready[i]!==1) $fatal(1,"unknown arbitration");
                    else if (dut.cluster.req_write[i]===1)
                        $fdisplay(fo,"W %0d %0d %0d %08x",cycle,j,dut.cluster.req_addr[12*i+:12],dut.cluster.req_wdata[32*i+:32]);
                    else if (dut.cluster.req_write[i]===0)
                        $fdisplay(fo,"R %0d %0d %0d",cycle,j,dut.cluster.req_addr[12*i+:12]);
                    else $fatal(1,"unknown write");
                end
            end
            for(i=0;i<4*CORES;i=i+1) if(done_valid[i])begin
                if(live[i]<0 || cmd_valid[i] || done_code[4*i+:4]!==0)
                    $fatal(1,"bad done at %0d lane %0d id %0d code %0d",cycle,i,live[i],done_code[4*i+:4]);
                $fdisplay(fo,"D %0d %0d",cycle,i);
                s=live[i]>=ntrain;
                active[s]=active[s]-1;
                live[i]=-1;
            end
`endif
            tick();cycle=cycle+1;
        end
        in_valid=0;#2;
        if (idle!==3 || failed!==0) $fatal(1,"hardware drain");
`ifndef MAPPED
        if(sent[0]!=limit[0] || sent[1]!=limit[1] || active[0]+active[1]!=0)
            $fatal(1,"missing commands");
`endif
        $fdisplay(fo,"Z %0d",cycle);
        for(i=0;i<nout;i=i+1)begin
            if($fscanf(fi,"%d",addr)!=1)$fatal(1,"readback list");
            host(0,addr,0);
        end
        $fclose(fi);$fclose(fo);
        $display("PASS cycles=%0d jobs=%0d readback=%0d",cycle,ntrain+ninfer,nout);
        $finish;
    end
endmodule
