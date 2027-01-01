`timescale 1ns/1ps
// The 32-word test RAM is the selected group-local record.
// All checks are at the pins and are valid on zero-delay mapped gates.
module tb_tile;
    reg clk,reset,drain,cmd_valid,cmd_bf16,done_ready;
    reg [35:0] cmd_base;
    reg [4:0] cmd_beats;
    wire cmd_ready,drained,done_valid;
    wire [1:0] status;
    wire [4:0] flags;
    wire req_valid,req_write,req_parity,rsp_ready;
    wire [35:0] req_addr;
    wire [63:0] req_wdata;
    reg req_ready,rsp_valid,rsp_error,rsp_parity;
    reg [63:0] rsp_rdata;
    m12_tile dut(.*);
    reg [63:0] ram[0:31];
    reg [63:0] answer;
    reg [1:0] status_ref;
    reg [4:0] flags_ref;
    integer file,n,count,i,k,cycle,delay_count,timeout,stall,fault,target,nr,nw;
    integer reads,writes,completed,aborted,held_req,held_done;
    reg [8*1024-1:0] path;

    task tick;
        begin
            #4; clk=1; #5; clk=0; #1;
            cycle=cycle+1;
        end
    endtask
    task flush;
        begin
            reset=1; #1;
            if ({cmd_ready,done_valid,req_valid,rsp_ready,drained}!==5'b0)
                $fatal(1,"reset gating job=%0d",count);
            tick; reset=0; drain=0; #1;
            aborted=aborted+1;
        end
    endtask
    task transact;
        input integer word;
        input store;
        reg [35:0] address;
        reg [63:0] data;
        reg [4:0] location;
        begin
            address=cmd_base+word*8;
            data=store ? answer : 64'd0;
            timeout=0;
            while (req_valid!==1) begin
                if (done_valid!==0 || rsp_ready!==0 || timeout>40)
                    $fatal(1,"missing offer job=%0d word=%0d",count,word);
                tick; timeout=timeout+1;
            end
            delay_count=stall==2 ? 257 : stall ? (count+word)%7 : 0;
            if (store && fault==7) delay_count=11;
            for (k=delay_count;k>=0;k=k-1) begin
                req_ready=(k==0 && !(store && fault==7)); #1;
                if ({req_valid,req_addr,req_write,req_wdata}!=={1'b1,address,store,data})
                    $fatal(1,"offer mismatch job=%0d word=%0d got=%h expected=%h",count,word,req_wdata,data);
                if (req_parity!==^{store,address,data}) $fatal(1,"request parity job=%0d",count);
                if ({cmd_ready,done_valid,drained,rsp_ready}!==4'b0)
                    $fatal(1,"early handshake job=%0d",count);
                if (!req_ready) held_req=held_req+1;
                if (req_ready) begin
                    location=req_addr[7:3];
                    if (req_write) ram[location]=req_wdata;
                end
                tick;
            end
            req_ready=0;
            if (store && fault==7) begin
                flush;
                disable transact;
            end
            if (store) begin
                writes=writes+1;
                // Sampled offer was checked above. Re-read committed RAM below.
                if (ram[31]!==answer) $fatal(1,"store image job=%0d",count);
            end else reads=reads+1;
            if (fault==5) begin
                flush;
                disable transact;
            end
            rsp_rdata=store ? 64'ha59100fe73021ac3 : ram[location];
            rsp_error=store ? fault==4 : fault==2 && word==target;
            rsp_parity=^{store,address,rsp_error,rsp_rdata};
            if (store ? fault==3 : fault==1 && word==target) rsp_parity=~rsp_parity;
            delay_count=stall==2 ? 83 : stall ? (word+3*count)%9 : 0;
            for (k=delay_count;k>=0;k=k-1) begin
                rsp_valid=k==0; #1;
                if ({rsp_ready,req_valid,done_valid,drained}!==4'b1000)
                    $fatal(1,"response protocol job=%0d",count);
                tick;
            end
            rsp_valid=0; rsp_rdata=0; rsp_error=0; rsp_parity=0;
            if (fault==6) begin
                repeat (3) tick;
                flush;
            end
        end
    endtask
    task job;
        begin
            if ({cmd_ready,drained,done_valid,req_valid,rsp_ready}!==5'b10000)
                $fatal(1,"idle job=%0d",count);
            cmd_valid=1; tick; cmd_valid=0; drain=1; #1;
            for (i=0;i<nr;i=i+1) transact(i,0);
            if (nw || fault==7) transact(31,1);
            if (fault>=5 && fault<=7) disable job;
            timeout=0;
            while (done_valid!==1) begin
                if ({req_valid,rsp_ready,drained,cmd_ready}!==4'b0 || timeout>40)
                    $fatal(1,"unexpected traffic job=%0d",count);
                tick; timeout=timeout+1;
            end
            delay_count=stall==2 ? 311 : stall ? 7 : 0;
            for (k=delay_count;k>=0;k=k-1) begin
                done_ready=(k==0 && fault!=8); #1;
                if ({done_valid,status,flags}!=={1'b1,status_ref,flags_ref})
                    $fatal(1,"completion mismatch job=%0d status=%h flags=%h",count,status,flags);
                if ({req_valid,rsp_ready,drained,cmd_ready}!==4'b0)
                    $fatal(1,"completion traffic job=%0d",count);
                if (!done_ready) held_done=held_done+1;
                tick;
            end
            done_ready=0;
            if (fault==8) begin
                flush;
                disable job;
            end
            completed=completed+1;
            if ({drained,cmd_ready,done_valid}!==3'b100) $fatal(1,"drain job=%0d",count);
            drain=0; #1;
        end
    endtask
    initial begin
        clk=0; reset=1; drain=0; cmd_valid=0; done_ready=0;
        req_ready=0; rsp_valid=0; rsp_error=0; rsp_parity=0; rsp_rdata=0;
        count=0; cycle=0; reads=0; writes=0; completed=0; aborted=0; held_req=0; held_done=0;
        if (!$value$plusargs("CASES=%s",path)) $fatal(1,"missing +CASES");
        file=$fopen(path,"r");
        if (!file) $fatal(1,"cannot read cases");
        tick; reset=0; #1;
        while (!$feof(file)) begin
            n=$fscanf(file,"%h %h %h %h %h %h %h %h %h %h %h\n",
                cmd_base,cmd_beats,cmd_bf16,stall,fault,target,nr,nw,answer,status_ref,flags_ref);
            if (n!=11) $fatal(1,"bad header");
            for (i=0;i<31;i=i+1) begin
                n=$fscanf(file,"%h\n",ram[i]);
                if (n!=1) $fatal(1,"bad word");
            end
            ram[31]=64'hbaadc0debaadc0de;
            count=count+1;
            job;
            if (ram[31] !== (nw ? answer : 64'hbaadc0debaadc0de))
                $fatal(1,"record mismatch job=%0d",count);
        end
        $fclose(file);
        $display("PASS jobs=%0d completed=%0d reset=%0d reads=%0d stores=%0d cycles=%0d req_stall=%0d done_stall=%0d",
            count,completed,aborted,reads,writes,cycle,held_req,held_done);
        $finish;
    end
endmodule
