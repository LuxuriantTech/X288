// One reset, 32 weight refills. No activations or reference scores cross the host port.
`timescale 1ns/10ps
module tb_stream #(parameter HASH=0, PIPE=0);
    reg clk=0, reset=1;
    reg [1:0] in_valid=0, in_last=0;
    reg [159:0] in_data=0;
    wire [1:0] in_ready,idle,failed;
    reg host_req_valid=0, host_req_write=0, host_rsp_ready=0;
    reg [11:0] host_req_addr=0;
    reg [31:0] host_req_wdata=0;
    wire host_req_ready,host_rsp_valid,host_rsp_error;
    wire [31:0] host_rsp_rdata;
    m12_dispatch #(.CORES(8),.XOR_BANK(HASH)) dut (.*);
    integer fi, fo, i, k, port, tiles, words, count, idx, addr, cycles, elapsed=0;
    reg [31:0] data;
    reg [79:0] job[0:629];
    integer last[0:629];

    task tick;
        begin #2;clk=1;#4;clk=0;#4;elapsed=elapsed+1;end
    endtask
    // With PIPE=1 every response except the last shares its edge with a new request.
    reg pending=0;
    reg [11:0] previous;
    task advance;
        input valid, wr;
        input [11:0] a;
        input [31:0] v;
        begin
            host_req_valid=valid;host_req_addr=a;host_req_wdata=v;host_req_write=wr;
            host_rsp_ready=1;#2;
            if(idle!==3 || failed!==0 || (valid && host_req_ready!==1)) $fatal(1,"burst grant");
            if(host_rsp_valid!==pending || (pending && host_rsp_error!==0)) $fatal(1,"burst response");
            if(pending && !wr) $fdisplay(fo,"H %0d %08x",previous,host_rsp_rdata);
            tick();previous=a;pending=valid;
            host_req_valid=0;host_rsp_ready=0;
        end
    endtask
    task transfer;
        input wr;
        input [11:0] a;
        input [31:0] v;
        begin
            host_req_valid=1;host_req_addr=a;host_req_wdata=v;host_req_write=wr;#2;
            if(host_req_ready!==1 || idle!==3 || failed!==0) $fatal(1,"host grant");
            tick();
            host_req_valid=0;host_rsp_ready=1;#2;
            if(host_rsp_valid!==1 || host_rsp_error!==0) $fatal(1,"host response");
            if(!wr) $fdisplay(fo,"H %0d %08x",a,host_rsp_rdata);
            tick();host_rsp_ready=0;
        end
    endtask

    initial begin
        fi=$fopen("drive.txt","r");fo=$fopen("trace.txt","w");
        if(!fi || !fo || $fscanf(fi,"%d",tiles)!=1 || tiles!=32) $fatal(1,"file");
        repeat(3) tick();
        elapsed=0;reset=0;
        for(k=0;k<tiles;k=k+1) begin
            if($fscanf(fi,"%d %d",words,count)!=2 || count!=630 ||
                words!=(k==0 ? 3525 : 2400)) $fatal(1,"shape");
            for(i=0;i<words;i=i+1)begin
                if($fscanf(fi,"%d %h",addr,data)!=2) $fatal(1,"invalid weight");
                if(!((addr>=976 && addr<3056) || (addr>=3536 && addr<3856) ||
                    (!k && ((addr>=0 && addr<975) || (addr>=3856 && addr<4006)))))
                    $fatal(1,"host access outside image");
                if(PIPE) advance(1,1,addr,data); else transfer(1,addr,data);
            end
            if(PIPE) advance(0,1,0,0);
            for(i=0;i<count;i=i+1)
                if($fscanf(fi,"%h %d",job[i],last[i])!=2) $fatal(1,"job");
            idx=0;cycles=0;
            while(idx<count || idle!==3)begin
                if(cycles>=100000) $fatal(1,"no forward progress");
                in_valid=0;
                if(idx<count) begin
                    in_valid[1]=1;in_data[159:80]=job[idx];in_last[1]=last[idx];
                end
                #3;
                if(failed!==0 || (^in_ready)===1'bx) $fatal(1,"bad command or response");
                if(in_valid[1] && in_ready[1]) idx=idx+1;
                if((^dut.cluster.req_valid)===1'bx) $fatal(1,"unknown request");
                for(port=0;port<8;port=port+1)
                    if(dut.cluster.req_valid[port] && dut.cluster.req_ready[port] && dut.cluster.req_write[port])
                        $fdisplay(fo,"W %0d %0d %0d %08x",cycles,port,
                            dut.cluster.req_addr[port*12+:12],dut.cluster.req_wdata[port*32+:32]);
                tick();cycles=cycles+1;
            end
            in_valid=0;#2;
            if(idle!==3 || failed!==0) $fatal(1,"incomplete tile");
            $fdisplay(fo,"T %0d %0d %0d %0d",k,words,cycles,elapsed);
            $fflush(fo);
        end
        for(i=3856;i<4006;i=i+1)
            if(PIPE) advance(1,0,i,0); else transfer(0,i,0);
        if(PIPE) advance(0,0,0,0);
        $fdisplay(fo,"Z %0d",elapsed);
        $fclose(fi);$fclose(fo);
        $display("PASS %0d",elapsed);
        $finish;
    end
endmodule
