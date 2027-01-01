// Simulation only. The physical memory is a sparse sorted (stack, local_byte) table.
module tb_cluster;
    `include "case.svh"
    reg clk=0, reset=0;
    reg [3:0] cmd_valid=0, done_ready=0;
    reg [7:0] cmd_op;
    reg [163:0] cmd_a, cmd_b, cmd_dst;
    reg [63:0] cmd_beats, cmd_scale;
    wire [3:0] cmd_ready, done_valid;
    wire [7:0] status;
    wire req_valid, req_write, rsp_ready;
    wire [40:0] req_addr;
    wire [4:0] req_stack;
    wire [35:0] req_local;
    wire [63:0] req_wdata;
    wire [1:0] req_core;
    reg req_ready=0, rsp_valid=0, rsp_error=0;
    reg [63:0] rsp_rdata=0;
    x288_cluster #(.S(S), .C(C)) dut(.*);

    reg [168:0] words [0:WORDS-1];
    reg [63:0] memory [0:WORDS-1];
    reg [190:0] commands [0:ROUNDS*4-1];
    reg [147:0] trace [0:TRANSFERS-1];
    reg [15:0] pos [0:3], remaining [0:3];
    reg [1:0] wanted [0:3], stalled_status [0:3];
    integer waited [0:3];
    integer r, i, j, expected, chosen, row, delay, cursor=0;
    integer ticks=0, reads=0, writes=0, replies=0, completions=0, errors=0, rejected=0;
    integer blocked=0, held_done=0, contested=0, max_bypass=0, response_wait=0;
    integer grants [0:3];
    reg [3:0] sent, finished, hold_done, take, done_take;
    reg [31:0] rng=32'h5eead123;
    reg [1:0] owner;
    reg [148:0] held_req;
    reg was_held=0, busy=0, pending_write, pending_error;
    reg [63:0] pending_value;
    reg [40:0] logical_ref, physical_ref;
    reg [63:0] value_ref;
    reg wr_ref, err_ref;
    wire [148:0] bundle = {req_core, req_write, req_addr, req_stack, req_local, req_wdata};
    wire [40:0] key = {req_stack, req_local};

    function automatic integer lookup(input [40:0] target);
        integer lo, hi, mid;
        begin
            lo=0; hi=WORDS-1; lookup=-1;
            while (lo<=hi) begin
                mid=(lo+hi)/2;
                if (words[mid][168:128] == target) begin lookup=mid; lo=hi+1; end
                else if (words[mid][168:128] < target) lo=mid+1;
                else hi=mid-1;
            end
        end
    endfunction

    task pulse;
        begin #1; clk=1; #2; clk=0; #2; end
    endtask
    task load_round(input integer n);
        begin
            for (i=0; i<4; i=i+1)
                {cmd_op[2*i +: 2], cmd_a[41*i +: 41], cmd_b[41*i +: 41],
                 cmd_dst[41*i +: 41], cmd_beats[16*i +: 16], cmd_scale[16*i +: 16],
                 wanted[i], pos[i], remaining[i]} = commands[4*n+i];
        end
    endtask
    task abort_all;
        begin
            reset=1; #1;
            if ({cmd_ready,done_valid,req_valid,rsp_ready} !== 10'b0) $fatal(1,"reset gating");
            pulse(); reset=0; #1;
            if (cmd_ready !== 4'hf || done_valid !== 0 || req_valid !== 0 || rsp_ready !== 0)
                $fatal(1,"aborted work survived reset");
        end
    endtask

    initial begin
        $readmemh("words.hex", words);
        $readmemh("desc.hex", commands);
        $readmemh("trace.hex", trace);
        for (i=0; i<WORDS; i=i+1) memory[i]=words[i][127:64];
        for (i=0; i<4; i=i+1) begin waited[i]=0; grants[i]=0; end
        load_round(0);
        abort_all();
        // Cancel one locked grant, then cancel an accepted transfer. The peer
        // drops its pending transaction on joint reset. Previously stored data persists.
        cmd_valid=15; pulse(); cmd_valid=0; pulse();
        if (!req_valid || !dut.locked) $fatal(1,"expected blocked grant");
        abort_all();
        cmd_valid=15; pulse(); cmd_valid=0; req_ready=1; pulse();
        if (!rsp_ready || req_valid) $fatal(1,"expected pending read");
        abort_all();
        rsp_valid=1; pulse(); rsp_valid=0;
        if (rsp_ready || cmd_ready!==4'hf || done_valid!==0) $fatal(1,"unsolicited response");

        for (r=0; r<ROUNDS; r=r+1) begin
            load_round(r);
            sent=0; finished=0; hold_done=0;
            while (finished != 15) begin
                ticks=ticks+1;
                if (ticks > 200000) $fatal(1,"timeout round=%0d",r);
                rng={rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
                // New, higher-priority contenders arrive while core 2 is held.
                cmd_valid=(ticks<=2 ? 4'b0100 : 4'hf) & ~sent;
                done_ready=hold_done & rng[11:8];
                req_ready=(ticks>5) && (rng[3:2]!=0);
                rsp_valid=busy && delay==0;
                rsp_error=busy && pending_error;
                rsp_rdata=busy ? pending_value : 0;
                #2;
                take=cmd_valid & cmd_ready;
                done_take=done_valid & done_ready;
                if (rsp_ready !== busy) $fatal(1,"response state mismatch");
                if (dut.returning !== (rsp_valid ? (4'b1 << owner) : 4'b0))
                    $fatal(1,"wrong response owner");
                if (req_valid !== (!busy && |dut.ask)) $fatal(1,"request dropped or duplicated");
                if (was_held && (!req_valid || held_req !== bundle)) $fatal(1,"unstable stalled grant");
                if (req_valid && !was_held) begin
                    expected=-1;
                    for (j=0; j<4; j=j+1)
                        if (expected<0 && dut.ask[(cursor+j)%4]) expected=(cursor+j)%4;
                    if (req_core !== expected[1:0]) $fatal(1,"round-robin violation");
                end
                was_held=req_valid && !req_ready;
                if (was_held) begin held_req=bundle; blocked=blocked+1; end
                if (busy) begin
                    if (rsp_valid) begin
                        if (!pending_error && pending_write) memory[row]=pending_value;
                        replies=replies+1; busy=0;
                    end else begin delay=delay-1; response_wait=response_wait+1; end
                end else if (req_valid && req_ready) begin
                    chosen=req_core;
                    if (remaining[chosen]==0) $fatal(1,"unexpected transfer by core=%0d",chosen);
                    if (dut.accept !== (4'b1 << req_core)) $fatal(1,"wrong request handshake");
                    if ((dut.ask & (dut.ask-1))!=0) contested=contested+1;
                    for (j=0; j<4; j=j+1) begin
                        if (dut.ask[j] && chosen!=j) waited[j]=waited[j]+1;
                        else waited[j]=0;
                        if (waited[j]>max_bypass) max_bypass=waited[j];
                        if (waited[j]>3) $fatal(1,"starvation");
                    end
                    {wr_ref,err_ref,logical_ref,physical_ref,value_ref}=trace[pos[chosen]];
                    if (req_addr!==logical_ref || key!==physical_ref || req_write!==wr_ref)
                        $fatal(1,"address/op mismatch round=%0d core=%0d trace=%0d",r,chosen,pos[chosen]);
                    row=lookup(key);
                    if (row<0) $fatal(1,"unmapped physical word");
                    if (req_write) begin
                        writes=writes+1;
                        if (req_wdata!==value_ref) $fatal(1,"wrong math round=%0d core=%0d, got=%h want=%h",r,chosen,req_wdata,value_ref);
                    end else begin
                        reads=reads+1;
                        if (memory[row]!==value_ref) $fatal(1,"stale physical read");
                    end
                    pos[chosen]=pos[chosen]+1; remaining[chosen]=remaining[chosen]-1;
                    grants[chosen]=grants[chosen]+1;
                    pending_write=req_write; pending_error=err_ref;
                    pending_value=req_write ? req_wdata : memory[row];
                    busy=1; owner=req_core; cursor=(chosen+1)%4; delay=rng[6:4];
                end
                for (i=0; i<4; i=i+1) begin
                    if (hold_done[i] && (!done_valid[i] || status[2*i +: 2]!==stalled_status[i]))
                        $fatal(1,"completion changed under backpressure");
                    hold_done[i]=done_valid[i] && !done_ready[i];
                    if (hold_done[i]) begin
                        stalled_status[i]=status[2*i +: 2]; held_done=held_done+1;
                    end
                    if (done_take[i]) begin
                        if (!sent[i] || finished[i] || remaining[i]!=0 || status[2*i +: 2]!==wanted[i])
                            $fatal(1,"unexpected completion round=%0d core=%0d",r,i);
                        if (wanted[i]==2) errors=errors+1;
                        if (wanted[i]==1) rejected=rejected+1;
                        completions=completions+1;
                    end
                end
                sent=sent|take; finished=finished|done_take;
                pulse();
            end
        end
        if (busy || req_valid || done_valid || cmd_ready!==15) $fatal(1,"not drained");
        for (i=0; i<WORDS; i=i+1)
            if (memory[i]!==words[i][63:0]) $fatal(1,"wrong final physical word index %0d",i);
        if (replies!=TRANSFERS || reads+writes!=TRANSFERS || max_bypass!=3 || !blocked ||
            !held_done || !contested || !response_wait || errors!=3 || rejected!=12)
            $fatal(1,"coverage incomplete");
        $display("PASS cycles=%0d reads=%0d writes=%0d responses=%0d completions=%0d error_completions=%0d rejected=%0d stalled_request_cycles=%0d stalled_completion_cycles=%0d delayed_response_cycles=%0d contested_grants=%0d max_bypass=%0d core0=%0d core1=%0d core2=%0d core3=%0d abort_cases=2",ticks,reads,writes,replies,completions,errors,rejected,blocked,held_done,response_wait,contested,max_bypass,grants[0],grants[1],grants[2],grants[3]);
        $finish;
    end
endmodule
