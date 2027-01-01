// Reference bank peers and independent reconstruction of physical addresses.
module tb_chiplet;
    reg clk, reset, drain, cmd_valid, done_ready;
    reg [37:0] cmd_base;
    reg [4:0] cmd_beats;
    wire cmd_ready, drained, done_valid;
    wire [1:0] status;
    wire [63:0] failed;
    wire [2:0] req_valid, req_write, req_parity, rsp_ready;
    wire [107:0] req_addr;
    wire [191:0] req_wdata;
    reg [2:0] req_ready, rsp_valid, rsp_error, rsp_parity;
    reg [191:0] rsp_rdata;
    m12_chiplet dut (.*);
    reg [63:0] ram [0:2047];
    reg [63:0] expected [0:63];
    integer seen [0:63];
    integer delay [0:2];
    integer last_new [0:2];
    reg [2:0] occupied, held;
    reg [100:0] pinned [0:2];
    reg [1:0] expected_status;
    reg [63:0] expected_failed;
    reg [35:0] addr;
    reg [63:0] value, physical;
    reg [63:0] wrote;
    reg [31:0] rng;
    reg error, flip;
    integer file, n, id, kind, i, j, c, lane, cycles, issued, reads, writes;
    integer peak, stalls, blocked, responses, flips, errs;

    task tick;
        begin #2; clk=1; #2; clk=0; #1; end
    endtask
    task clear_peer;
        begin
            req_ready=0; occupied=0; held=0; rsp_valid=0; rsp_error=0;
            rsp_parity=0; rsp_rdata=0; wrote=0;
            for (j=0; j<3; j=j+1) begin delay[j]=0; last_new[j]=-1; end
            for (i=0; i<64; i=i+1) seen[i]=0;
        end
    endtask
    task step;
        begin
            rng = {rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
            req_ready = kind == 1 ? 7 : (rng[2:0] | rng[7:5]);
            if (kind == 0) req_ready = 3'b110;
            if (kind == 2 && cycles < 60) req_ready[0]=0;
            for (j=0; j<3; j=j+1)
                rsp_valid[j] = occupied[j] && delay[j] == 0;
            #2;
            if (drain && (cmd_ready || drained)) $fatal(1,"premature drain");
            issued=0;
            for (j=0; j<3; j=j+1) begin
                if (held[j] && (!req_valid[j] ||
                    pinned[j] !== {req_write[j],req_addr[j*36 +: 36],req_wdata[j*64 +: 64]}))
                    $fatal(1,"offer changed while stalled");
                if (req_valid[j] && occupied[j]) $fatal(1,"bank overlap");
                if (rsp_ready[j] !== occupied[j]) $fatal(1,"reply ownership");
                if (occupied[j] && !rsp_valid[j]) begin
                    delay[j]=delay[j]-1;
                    blocked=blocked+1;
                end
                if (rsp_valid[j] && rsp_ready[j]) begin
                    occupied[j]=0;
                    responses=responses+1;
                end
                held[j]=req_valid[j] && !req_ready[j];
                if (held[j]) begin
                    pinned[j]={req_write[j],req_addr[j*36 +: 36],req_wdata[j*64 +: 64]};
                    stalls=stalls+1;
                end
                if (req_valid[j] && req_ready[j]) begin
                    if (kind == 4) $fatal(1,"invalid command issued traffic");
                    addr=req_addr[j*36 +: 36];
                    value=req_wdata[j*64 +: 64];
                    if (req_parity[j] !== ^{req_write[j],addr,value}) $fatal(1,"request integrity");
                    if ((^addr) === 1'bx || addr >= 36'd48000000000 || addr[2:0] != 0)
                        $fatal(1,"bad bank address");
                    physical=((addr/256)*64'd3+j)*256+addr%256;
                    if (physical < cmd_base || physical >= cmd_base+64'd16384)
                        $fatal(1,"address out of frame");
                    c=(physical-cmd_base)/256;
                    lane=physical[7:3];
                    error=0; flip=0;
                    if (req_write[j]) begin
                        if (lane != 31 || seen[c] != cmd_beats || wrote[c]) $fatal(1,"write ordering");
                        if (value !== expected[c]) $fatal(1,"CPU mismatch case=%0d core=%0d",id,c);
                        wrote[c]=1;
                        error=kind == 3 && c == 31;
                        if (!error) ram[32*c+31]=value;
                        writes=writes+1;
                        value=0;
                    end else begin
                        if (lane != seen[c] || lane >= cmd_beats || wrote[c]) $fatal(1,"read ordering");
                        if (lane == 0) begin
                            if (last_new[j] >= c) $fatal(1,"wrong arbitration order");
                            last_new[j]=c;
                        end
                        seen[c]=seen[c]+1;
                        reads=reads+1;
                        value=ram[c*32+lane];
                        error=kind == 3 && c==5 && lane==1;
                        flip=kind == 3 && c==63 && lane==0;
                    end
                    flips=flips+flip; errs=errs+error;
                    occupied[j]=1;
                    delay[j]=kind==1 ? 0 : (rng >> (j*4+10)) & 3;
                    rsp_error[j]=error;
                    rsp_rdata[j*64 +: 64]=value;
                    rsp_parity[j]= (^{req_write[j],addr,error,value}) ^ flip;
                    issued=issued+1;
                end
            end
            if (issued>peak) peak=issued;
            cycles=cycles+1;
            if (cycles>15000) $fatal(1,"timeout");
            tick();
        end
    endtask
    initial begin
        clk=0; reset=1; drain=0; cmd_valid=0; done_ready=0;
        cmd_base=0; cmd_beats=0; rng=32'h5aa5dcaf;
        clear_peer();
        tick();
        reset=0;
        file=$fopen("cases.txt","r");
        if (!file) $fatal(1,"no inputs");
        while (!$feof(file)) begin
            n=$fscanf(file,"%h %h %h %h %h %h\n",id,kind,cmd_base,cmd_beats,expected_status,expected_failed);
            if (n!=6) $fatal(1,"bad header");
            clear_peer();
            cycles=0; reads=0; writes=0; peak=0; stalls=0; blocked=0; responses=0; flips=0; errs=0;
            if (kind!=4) for (i=0; i<64; i=i+1) begin
                n=$fscanf(file,"%h\n",expected[i]);
                if (n!=1) $fatal(1,"bad expected result");
                for (j=0; j<cmd_beats; j=j+1) begin
                    n=$fscanf(file,"%h\n",value);
                    ram[i*32+j]=value;
                    if (n!=1) $fatal(1,"bad operand");
                end
                ram[i*32+31]=64'hcccccccccccccccc;
            end
            #1;
            if (cmd_ready !== 1) $fatal(1,"not idle");
            cmd_valid=1; tick();
            // Keep a second command pending to check drain blocks ingress.
            drain=1; #1;
            if (kind==0) begin
                step();
                if (occupied !== 3'b110 || held !== 3'b001) $fatal(1,"reset setup");
                reset=1; #1;
                if ({req_valid,rsp_ready,cmd_ready,drained} !== 0) $fatal(1,"reset gating");
                tick(); clear_peer(); reset=0; #1;
                if (!drained || done_valid || req_valid) $fatal(1,"reset cancellation");
            end else begin
                while (!done_valid) step();
                if (occupied || held || req_valid || reads+writes!=responses) $fatal(1,"undrained");
                repeat (4) begin
                    if ({done_valid,status,failed} !== {1'b1,expected_status,expected_failed} ||
                        cmd_ready || drained || req_valid) $fatal(1,"completion stability");
                    tick();
                end
                if (kind!=4) for (i=0; i<64; i=i+1) begin
                    if (ram[i*32+31] !== (expected_failed[i] ? 64'hcccccccccccccccc : expected[i]))
                        $fatal(1,"store integrity core=%0d",i);
                    if (seen[i] != ((kind==3 && i==5) ? 2 : (kind==3 && i==63) ? 1 : cmd_beats))
                        $fatal(1,"missed work");
                end
                done_ready=1; tick(); done_ready=0;
                if (!drained || cmd_ready || done_valid) $fatal(1,"drain ack");
            end
            $display("PASS id=%0d cycles=%0d reads=%0d writes=%0d peak=%0d stalls=%0d waits=%0d replies=%0d parity_faults=%0d bank_faults=%0d",
                     id,cycles,reads,writes,peak,stalls,blocked,responses,flips,errs);
            cmd_valid=0; drain=0;
        end
        $fclose(file);
        $finish;
    end
endmodule
