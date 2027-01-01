// An external descriptor driver. It cannot see the golden outputs.
// All operands, gradients, activations and updates use the real SRAM port.
module tb_run #(parameter HASH=0);
    reg clk=0, reset=1;
`ifdef HW_DRIVER
    reg [1:0] in_valid=0, in_last=0;
    reg [159:0] in_data=0;
    wire [1:0] in_ready, idle, failed;
    integer sent[0:1];
    `ifndef CELL_NETLIST
    wire [15:0] cmd_valid=dut.cmd_valid, cmd_ready=dut.cmd_ready;
    wire [1279:0] cmd_data=dut.cmd_data;
    wire [15:0] done_valid=dut.done_valid;
    wire [63:0] done_code=dut.done_code;
    `endif
    `define ARRAY dut.cluster
`else
    `define ARRAY dut
    reg [15:0] cmd_valid=0;
    wire [15:0] cmd_ready, done_valid;
    wire [63:0] done_code;
    reg [1279:0] cmd_data=0;
`endif
    reg host_req_valid=0, host_req_write=0, host_rsp_ready=0;
    reg [11:0] host_req_addr=0;
    reg [31:0] host_req_wdata=0;
    wire host_req_ready,host_rsp_valid,host_rsp_error;
    wire [31:0] host_rsp_rdata;

`ifdef EXTERNAL_RAM
    wire [3:0] bank_we, bank_re;
    wire [39:0] bank_row;
    wire [131:0] bank_wdata, bank_rdata;
    genvar bank;
    generate for(bank=0;bank<4;bank=bank+1) begin: ram
        reg [32:0] mem[0:1023], q;
        always @(posedge clk) begin
            if (bank_we[bank] && bank_re[bank]) $fatal(1,"port conflict");
            if (bank_we[bank]) mem[bank_row[10*bank+:10]]<=bank_wdata[33*bank+:33];
            if (bank_re[bank]) q<=mem[bank_row[10*bank+:10]];
        end
        assign bank_rdata[33*bank+:33]=q;
    end endgenerate
`endif

`ifdef HW_DRIVER
    m12_dispatch dut (
        .clk(clk), .reset(reset), .in_data(in_data), .in_last(in_last),
        .in_valid(in_valid), .in_ready(in_ready), .idle(idle), .failed(failed),
`else
`ifdef CELL_NETLIST
    m12_cluster dut (
`else
    m12_cluster #(.XOR_BANK(HASH)) dut (
`endif
`endif
`ifdef EXTERNAL_RAM
        .bank_we(bank_we),.bank_re(bank_re),.bank_wdata(bank_wdata),
        .bank_row(bank_row),.bank_rdata(bank_rdata),
`endif
`ifndef HW_DRIVER
        .clk(clk),.reset(reset),.cmd_data(cmd_data),.cmd_valid(cmd_valid),.cmd_ready(cmd_ready),
        .done_valid(done_valid),.done_ready(16'hffff),.done_code(done_code),
`endif
        .host_req_valid(host_req_valid),.host_req_ready(host_req_ready),.host_req_write(host_req_write),
        .host_req_addr(host_req_addr),.host_req_wdata(host_req_wdata),.host_rsp_valid(host_rsp_valid),
        .host_rsp_ready(host_rsp_ready),.host_rsp_error(host_rsp_error),.host_rsp_rdata(host_rsp_rdata));

    task tick;
        begin #2;clk=1;#4;clk=0;#4;end
    endtask
    integer fi, fo, i, j, cycle, mode, ninit, ntrain, ninfer, nout;
    reg [79:0] job[0:8191];
    integer last[0:8191];
    integer next_job[0:1], limit[0:1], active[0:1], stage_open[0:1];
    integer live[0:15];
    integer s, chosen, t, addr, ok;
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

`ifndef CELL_NETLIST
    wire [7:0] issuer, operation, requester;
    wire [3:0] issue;
    genvar u;
    generate for(u=0;u<4;u=u+1) begin: taps
        assign issuer[u*2+:2]=`ARRAY.cores[u].quad.core_cmd_id;
        assign operation[u*2+:2]=`ARRAY.cores[u].quad.core_cmd_op;
        assign requester[u*2+:2]=`ARRAY.cores[u].quad.mem_id;
        assign issue[u]=`ARRAY.cores[u].quad.core_cmd_valid && `ARRAY.cores[u].quad.core_cmd_ready;
    end endgenerate
`endif
    initial begin
        if (!$value$plusargs("MODE=%d",mode)) mode=1;
        if(mode<0 || mode>7) $fatal(1,"unknown schedule");
        fi=$fopen("drive.txt","r");fo=$fopen("trace.txt","w");
        if(!fi || !fo) $fatal(1,"missing input or log");
        if($fscanf(fi,"%d %d %d %d",ninit,ntrain,ninfer,nout)!=4 ||
           ntrain+ninfer>8192) $fatal(1,"bad header");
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
        for(i=0;i<16;i=i+1) live[i]=-1;
        active[0]=0;active[1]=0;stage_open[0]=1;stage_open[1]=1;
        cycle=0;
`ifdef HW_DRIVER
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
            `ifndef CELL_NETLIST
            for(i=0;i<16;i=i+1) if(cmd_valid[i]) begin
                s=dut.infer_grant[i];
                if(live[i]>=0 || sent[s]>=next_job[s] || cmd_data[i*80+:80]!==job[sent[s]])
                    $fatal(1,"lost or corrupted buffered descriptor");
                live[i]=sent[s];sent[s]=sent[s]+1;active[s]=active[s]+1;
            end
            `endif
            for(s=0;s<2;s=s+1) if(in_valid[s] && in_ready[s])next_job[s]=next_job[s]+1;
`else
        while(next_job[0]<limit[0] || next_job[1]<limit[1] || active[0]+active[1]>0) begin
            if(cycle>=500000) $fatal(1,"progress bound");
            cmd_valid=0;
            for(s=0;s<2;s=s+1)if(active[s]==0)stage_open[s]=1;
            // Last job marks a dependency barrier, not an artificial wave limit.
            for(i=0;i<16;i=i+1) if(live[i]<0) begin
                chosen=-1;
                if(mode==0 || mode==2) begin
                    t=(next_job[0]==limit[0] && active[0]==0)?1:0;
                    if(mode==2 || (i>=8)==t) chosen=t;
                end else if(mode==1 || mode==3) chosen=(i>=8);
                else if(mode==4) chosen=(i>=12);
                else if(mode==5) chosen=(i%4)>=2;
                else if(mode==6) chosen=(i%4)==3;
                else if(mode==7 && (i%4)==0) chosen=(i>=8);
                if(chosen>=0)begin
                    if(mode>=3 && mode<=6 && (!stage_open[chosen] || next_job[chosen]>=limit[chosen]))
                        chosen=1-chosen;
                    if(stage_open[chosen] && next_job[chosen]<limit[chosen]) begin
                        live[i]=next_job[chosen];
                        cmd_valid[i]=1;
                        cmd_data[80*i+:80]=job[live[i]];
                        next_job[chosen]=next_job[chosen]+1;
                        active[chosen]=active[chosen]+1;
                        if(last[live[i]]) stage_open[chosen]=0;
                    end
                end
            end
            #3;
`endif
`ifndef CELL_NETLIST
            if((cmd_valid & cmd_ready)!==cmd_valid) $fatal(1,"slot still busy");
            if((^done_valid)===1'bx) $fatal(1,"unknown completion");
            for(i=0;i<16;i=i+1) if(cmd_valid[i]) $fdisplay(fo,"C %0d %0d %0d",cycle,i,live[i]);
`else
    `ifndef HW_DRIVER
            if((cmd_valid & cmd_ready)!==cmd_valid) $fatal(1,"slot still busy");
            for(i=0;i<16;i=i+1) if(cmd_valid[i]) $fdisplay(fo,"C %0d %0d %0d",cycle,i,live[i]);
    `endif
`endif
`ifndef CELL_NETLIST
            if ((^issue)===1'bx || (^`ARRAY.req_valid)===1'bx) $fatal(1,"unknown handshake");
            for(i=0;i<4;i=i+1) begin
                if(issue[i]) $fdisplay(fo,"A %0d %0d %0d",cycle,4*i+issuer[i*2+:2],operation[i*2+:2]);
                if(`ARRAY.req_valid[i])begin
                    j=4*i+requester[i*2+:2];
                    if (`ARRAY.req_ready[i]===0)
                        $fdisplay(fo,"S %0d %0d %0d",cycle,j,`ARRAY.req_addr[12*i+:12]);
                    else if (`ARRAY.req_ready[i]!==1) $fatal(1,"unknown arbitration");
                    else if (`ARRAY.req_write[i]===1)
                        $fdisplay(fo,"W %0d %0d %0d %08x",cycle,j,`ARRAY.req_addr[12*i+:12],`ARRAY.req_wdata[32*i+:32]);
                    else if (`ARRAY.req_write[i]===0)
                        $fdisplay(fo,"R %0d %0d %0d",cycle,j,`ARRAY.req_addr[12*i+:12]);
                    else $fatal(1,"unknown write");
                end
            end
`endif
`ifdef HW_DRIVER
    `ifndef CELL_NETLIST
    `define TRACK_DONE
    `endif
`else
    `define TRACK_DONE
`endif
`ifdef TRACK_DONE
            for(i=0;i<16;i=i+1) if(done_valid[i])begin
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
`ifdef HW_DRIVER
        in_valid=0;#2;
        if (idle!==3 || failed!==0) $fatal(1,"hardware drain");
        `ifndef CELL_NETLIST
        if(sent[0]!=limit[0] || sent[1]!=limit[1] || active[0]+active[1]!=0)
            $fatal(1,"missing commands");
        `endif
`else
        cmd_valid=0;#2;
        if (cmd_ready!==16'hffff || done_valid!==0) $fatal(1,"drain");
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
