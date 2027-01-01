// External descriptor, host and fabric monitor. No per-core state peeks.
// The only hierarchical write flips a real SRAM parity bit while idle.
`timescale 1ns/1ps
module stress #(parameter XOR_BANK = 0);
    reg clk=0, reset=1;
    always #5 clk = ~clk;
    reg [15:0] cmd_valid=0, done_ready=0;
    reg [1279:0] cmd_data=0;
    wire [15:0] cmd_ready, done_valid;
    wire [63:0] done_code;
    reg host_req_valid=0, host_req_write=0, host_rsp_ready=1;
    reg [11:0] host_req_addr;
    reg [31:0] host_req_wdata;
    wire host_req_ready, host_rsp_valid, host_rsp_error;
    wire [31:0] host_rsp_rdata;
    m12_cluster #(.XOR_BANK(XOR_BANK)) dut(.*);

    reg [79:0] desc [0:31];
    reg [3:0] code [0:31];
    reg [31:0] expected [0:31], model [0:4095];
    reg parity [0:4095];
    integer stamp [0:4095];
    integer issued [0:15], current [0:15], delay_left [0:15];
    reg [31:0] stored, acked;
    reg [15:0] held_done;
    reg [63:0] held_code;
    reg [3:0] pending, held_req;
    reg [44:0] payload [0:3];
    reg [32:0] reply [0:3];
    integer write_id [0:3];
    integer accepted=0, finished=0, writes=0, acks=0, reads=0, errors=0;
    integer cmd_stall=0, done_stall=0, req_stall=0, all_active=0, simultaneous=0;
    integer cancelled=0, reset_writes=0, reset_acks=0, reset_done=0;
    integer group_id, mode, size, retired, age;
    integer p, j, k, lane, addr, owner, live;
    reg [3:0] used;
    integer bank;
    reg running=0;
    integer ack_errors=0;
    always @(posedge clk) begin
        if (reset) begin
            held_done=0; held_req=0; pending=0;
            for (lane=0;lane<16;lane=lane+1) current[lane]=-1;
        end else begin
            if ((^{cmd_ready,done_valid,dut.req_valid,dut.req_ready,
                    dut.rsp_valid,dut.rsp_ready}) === 1'bx)
                $fatal(1,"unknown control group=%0d",group_id);
            if (!running && (|done_valid || |dut.req_valid[3:0] || |dut.rsp_valid[3:0]))
                $fatal(1,"orphan traffic group=%0d",group_id);
            used=0;
            for (p=0;p<4;p=p+1) begin
                if (held_req[p] && (!dut.req_valid[p] ||
                        payload[p] !== {dut.req_write[p],dut.req_addr[p*12+:12],dut.req_wdata[p*32+:32]}))
                    $fatal(1,"unstable request group=%0d core=%0d",group_id,p);
                payload[p]={dut.req_write[p],dut.req_addr[p*12+:12],dut.req_wdata[p*32+:32]};
                held_req[p]=dut.req_valid[p] && !dut.req_ready[p];
                if (held_req[p]) req_stall=req_stall+1;
                if (dut.rsp_valid[p] !== pending[p])
                    $fatal(1,"missing/duplicate fabric reply group=%0d core=%0d",group_id,p);
                if (pending[p]) begin
                    if ({dut.rsp_error[p],dut.rsp_rdata[p*32+:32]} !== reply[p])
                        $fatal(1,"fabric payload group=%0d core=%0d",group_id,p);
                    if (dut.rsp_ready[p]) begin
                        pending[p]=0;
                        if (dut.rsp_error[p] && write_id[p]<0) errors=errors+1;
                        if (dut.rsp_error[p] && write_id[p]>=0) ack_errors=ack_errors+1;
                        if (write_id[p]>=0) begin
                            acked[write_id[p]]=1; acks=acks+1;
                        end
                    end
                end
                if (dut.req_valid[p] && dut.req_ready[p]) begin
                    if (pending[p] || (^{dut.req_write[p],dut.req_addr[p*12+:12]}) === 1'bx)
                        $fatal(1,"invalid fabric issue");
                    pending[p]=1;
                    addr=dut.req_addr[p*12+:12];
                    if (stamp[addr] !== group_id) $fatal(1,"unexpected address %0d group=%0d",addr,group_id);
                    bank=(addr&3) ^ (XOR_BANK ? ((addr>>2)&3) : 0);
                    if (used[bank]) $fatal(1,"double bank issue");
                    used[bank]=1;
                    if (dut.req_write[p]) begin
                        owner=-1;
                        for (j=4*p;j<4*p+4;j=j+1)
                            if (current[j]>=0 && desc[current[j]][35:24]==addr) owner=current[j];
                        if (owner<0 || stored[owner] || (code[owner]!=0 && mode!=4))
                            $fatal(1,"unsolicited/duplicate store group=%0d address=%0d",group_id,addr);
                        if (dut.req_wdata[p*32+:32] !== expected[owner])
                            $fatal(1,"store mismatch group=%0d job=%0d got=%h want=%h",
                                group_id,owner,dut.req_wdata[p*32+:32],expected[owner]);
                        model[addr]=expected[owner]; parity[addr]=0;
                        stored[owner]=1; writes=writes+1;
                        write_id[p]=owner; reply[p]={mode==4,32'd0};
                    end else begin
                        reads=reads+1;
                        write_id[p]=-1; reply[p]={parity[addr],model[addr]};
                    end
                end
            end
            if (&used) simultaneous=simultaneous+1;
            live=0;
            for (lane=0;lane<16;lane=lane+1) begin
                if (held_done[lane] && (!done_valid[lane] ||
                        done_code[4*lane+:4] !== held_code[4*lane+:4]))
                    $fatal(1,"unstable completion lane=%0d",lane);
                if (done_valid[lane]) begin
                    k=current[lane];
                    if (k<0 || done_code[4*lane+:4] !== code[k])
                        $fatal(1,"completion mismatch group=%0d lane=%0d job=%0d got=%d want=%d",
                            group_id,lane,k,done_code[4*lane+:4],code[k]);
                    if ((code[k]==0 || mode==4) !== (stored[k] && acked[k]))
                        $fatal(1,"missing or unacknowledged store group=%0d job=%0d",group_id,k);
                    if (done_ready[lane]) begin
                        retired=retired+1; finished=finished+1;
                        current[lane]=-1;
                    end else done_stall=done_stall+1;
                end
                if (cmd_valid[lane]) begin
                    if (cmd_ready[lane]) begin
                        if (current[lane]>=0) $fatal(1,"double allocation");
                        current[lane]=lane+16*issued[lane];
                        issued[lane]=issued[lane]+1;
                        accepted=accepted+1;
                    end else cmd_stall=cmd_stall+1;
                end
                if (current[lane]>=0) live=live+1;
            end
            if (live==16) all_active=all_active+1;
            held_done=done_valid & ~done_ready;
            held_code=done_code;
        end
    end

    // Called on falling edges, with no compute requests in flight.
    task host;
        input wr;
        input [11:0] address;
        input [31:0] value;
        begin
            host_req_addr=address; host_req_wdata=value;
            host_req_valid=1; host_req_write=wr;
            @(posedge clk);
            if (host_req_ready!==1 || host_rsp_valid!==0) $fatal(1,"host issue");
            @(negedge clk); host_req_valid=0;
            @(posedge clk);
            if (host_rsp_valid!==1 || host_rsp_error!==(wr ? 1'b0 : parity[address]) ||
                host_rsp_rdata!==(wr ? 32'b0 : value))
                $fatal(1,"host reply group=%0d addr=%0d",group_id,address);
            @(negedge clk);
        end
    endtask

    integer fd, groups, count, a, bad, i, idx, commits, start_accept, start_ack;
    reg [31:0] word;
    initial begin
        fd=$fopen("vectors.txt","r");
        if (!fd || $fscanf(fd,"%d",groups)!=1) $fatal(1,"vector header");
        repeat (3) @(negedge clk);
        reset=0;
        for (group_id=1;group_id<=groups;group_id=group_id+1) begin
            if ($fscanf(fd,"%d %d %d",size,mode,count)!=3) $fatal(1,"group header");
            for (i=0;i<count;i=i+1) begin
                if ($fscanf(fd,"%d %h %d",a,word,bad)!=3) $fatal(1,"memory image");
                host(1,a,word);
                model[a]=word; parity[a]=bad; stamp[a]=group_id;
                if (bad) begin
                    if (a%16 != 0) $fatal(1,"bad injection address");
                    dut.storage.banks[0].mem[a>>2][32]=~dut.storage.banks[0].mem[a>>2][32];
                end
            end
            for (i=0;i<size;i=i+1)
                if ($fscanf(fd,"%h %d %h",desc[i],code[i],expected[i])!=3) $fatal(1,"descriptor");
            for (i=0;i<16;i=i+1) begin
                issued[i]=0; delay_left[i]=1+((i*13+group_id*7)%29);
            end
            stored=0; acked=0; age=0; retired=0; running=1;
            commits=writes; start_accept=accepted; start_ack=acks;
            while (retired<size && !(mode==1 && age==17) &&
                    !(mode==2 && writes>commits) && !(mode==3 && &held_done)) begin
                for (i=0;i<16;i=i+1) begin
                    idx=i+16*issued[i];
                    cmd_valid[i]=idx<size && (mode!=0 || size==16 || age>=((i*5+group_id)%9));
                    if (cmd_valid[i]) cmd_data[80*i+:80]=desc[idx];
                    done_ready[i]=(mode==0 || mode==4) && done_valid[i] && delay_left[i]==0;
                    if (done_valid[i] && delay_left[i]>0) delay_left[i]=delay_left[i]-1;
                    if (done_ready[i]) delay_left[i]=1+((age+i)%31);
                end
                // The physical SRAM cannot report a write error. Emulate an
                // interconnect error only while its committed store replies.
                if (mode==4) begin
                    if (pending[0] && write_id[0]>=0) force dut.rsp_error[0]=1'b1;
                    else release dut.rsp_error[0];
                    if (pending[1] && write_id[1]>=0) force dut.rsp_error[1]=1'b1;
                    else release dut.rsp_error[1];
                    if (pending[2] && write_id[2]>=0) force dut.rsp_error[2]=1'b1;
                    else release dut.rsp_error[2];
                    if (pending[3] && write_id[3]>=0) force dut.rsp_error[3]=1'b1;
                    else release dut.rsp_error[3];
                end
                @(negedge clk);
                age=age+1;
                if (age>50000) $fatal(1,"timeout group=%0d retired=%0d",group_id,retired);
            end
            cmd_valid=0; done_ready=0; running=0;
            if (mode>=1 && mode<=3) begin
                if (accepted-start_accept!=size || retired!=0) $fatal(1,"reset coverage");
                if (mode==1 && writes!=commits) $fatal(1,"early reset too late");
                if (mode==2 && !(|(stored & ~acked))) $fatal(1,"no store awaiting reply");
                if (mode==3 && (stored!=32'hffff || acked!=stored)) $fatal(1,"reset before replies");
                cancelled=cancelled+size;
                reset_writes=reset_writes+writes-commits;
                reset_acks=reset_acks+acks-start_ack;
                if (mode==3) reset_done=reset_done+16;
                reset=1; @(negedge clk); reset=0;
            end
            repeat (10) @(negedge clk);
            for (i=0;i<size;i=i+1) begin
                a=desc[i][35:24];
                if ((mode==0 || mode==4) && model[a]!==expected[i]) $fatal(1,"final model");
                host(0,a,model[a]);
            end
        end
        $fclose(fd);
        $display("PASS map=%0d accepted=%0d retired=%0d cancelled=%0d stores=%0d acks=%0d reads=%0d parity_errors=%0d write_reply_errors=%0d cmd_stalls=%0d done_stalls=%0d req_stalls=%0d full_cycles=%0d four_bank_cycles=%0d flush_stores=%0d flush_acks=%0d flush_held=%0d",
                XOR_BANK,accepted,finished,cancelled,writes,acks,reads,errors,ack_errors,cmd_stall,done_stall,
                req_stall,all_active,simultaneous,reset_writes,reset_acks,reset_done);
        $finish;
    end
endmodule
