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
    reg [37:0] descriptor;
    reg [4:0] count;
    m12_chiplet dut (.cmd_base(descriptor), .cmd_beats(count), .*);
    reg [63:0] ram [0:2047];
    reg [63:0] expected [0:63];
    integer seen [0:63];
    integer delay [0:2];
    integer last_new [0:2];
    reg [2:0] occupied, held;
    reg [101:0] pinned [0:2];
    integer freeze [0:2];
    integer write_stalls, last_waits, wait_bank;
    reg [63:0] terminated;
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
            terminated=0; write_stalls=0; last_waits=0; wait_bank=-1;
            req_ready=0; occupied=0; held=0; rsp_valid=0; rsp_error=0;
            rsp_parity=0; rsp_rdata=0; wrote=0;
            for (j=0; j<3; j=j+1) begin delay[j]=0; last_new[j]=-1; freeze[j]=73; end
            for (i=0; i<64; i=i+1) seen[i]=0;
        end
    endtask
    task step;
        begin
            rng = {rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
            req_ready = kind == 1 ? 7 : (rng[2:0] | rng[7:5]);
            if (kind == 7 || kind == 8) req_ready = 7;
            if (kind == 0) req_ready = 3'b110;
            if (kind == 2 && cycles < 60) req_ready[0]=0;
            for (j=0; j<3; j=j+1) begin
                if (kind==9 && req_valid[j] && req_write[j] && freeze[j] > 0) begin
                    req_ready[j]=0;
                    freeze[j]=freeze[j]-1;
                    write_stalls=write_stalls+1;
                end
                rsp_valid[j] = occupied[j] && delay[j] == 0;
            end
            #2;
            if (cmd_ready !== 0 || drained !== 0) $fatal(1,"premature drain or admission");
            if ((^{req_valid,rsp_ready,done_valid}) === 1'bx) $fatal(1,"unknown control");
            issued=0;
            for (j=0; j<3; j=j+1) begin
                if (held[j] && (!req_valid[j] ||
                    pinned[j] !== {req_parity[j],req_write[j],req_addr[j*36 +: 36],req_wdata[j*64 +: 64]}))
                    $fatal(1,"offer changed while stalled");
                if (req_valid[j] && (^{req_write[j],req_addr[j*36 +: 36],req_wdata[j*64 +: 64],req_parity[j]}) !== 0)
                    $fatal(1,"request integrity");
                if (req_valid[j] && occupied[j]) $fatal(1,"bank overlap");
                if (rsp_ready[j] !== occupied[j]) $fatal(1,"reply ownership");
                if (occupied[j] && !rsp_valid[j]) begin
                    delay[j]=delay[j]-1;
                    blocked=blocked+1;
                    if (wait_bank==j) last_waits=last_waits+1;
                end
                if (rsp_valid[j] && rsp_ready[j]) begin
                    occupied[j]=0;
                    if (wait_bank==j) wait_bank=-1;
                    responses=responses+1;
                end
                held[j]=req_valid[j] && !req_ready[j];
                if (held[j]) begin
                    pinned[j]={req_parity[j],req_write[j],req_addr[j*36 +: 36],req_wdata[j*64 +: 64]};
                    stalls=stalls+1;
                end
                if (req_valid[j] && req_ready[j]) begin
                    if (kind == 4) $fatal(1,"invalid command issued traffic");
                    addr=req_addr[j*36 +: 36];
                    value=req_wdata[j*64 +: 64];
                    if (!req_write[j] && value !== 0) $fatal(1,"dirty read payload");
                    if ((^addr) === 1'bx || addr >= 36'd48000000000 || addr[2:0] != 0)
                        $fatal(1,"bad bank address");
                    physical=((addr/256)*64'd3+j)*256+addr%256;
                    if (physical < cmd_base || physical >= cmd_base+64'd16384)
                        $fatal(1,"address out of frame");
                    c=(physical-cmd_base)/256;
                    lane=physical[7:3];
                    if (terminated[c]) $fatal(1,"request after fault");
                    error=0; flip=0;
                    if (req_write[j]) begin
                        if (lane != 31 || seen[c] != cmd_beats || wrote[c]) $fatal(1,"write ordering");
                        if (value !== expected[c]) $fatal(1,"CPU mismatch case=%0d core=%0d",id,c);
                        wrote[c]=1;
                        error=kind == 3 && c == 31;
                        flip=kind==9 && (c==0 || c==32 || c==63);
                        if (!error) ram[32*c+31]=value;
                        writes=writes+1;
                        value=kind==9 ? 64'h8000000000000000 : 0;
                    end else begin
                        if (lane != seen[c] || lane >= cmd_beats || wrote[c]) $fatal(1,"read ordering");
                        if (lane == 0) begin
                            if (last_new[j] >= c) $fatal(1,"wrong arbitration order");
                            last_new[j]=c;
                        end
                        seen[c]=seen[c]+1;
                        reads=reads+1;
                        value=ram[c*32+lane];
                        error=(kind == 3 && c==5 && lane==1) || kind==8;
                        flip=kind == 3 && c==63 && lane==0;
                    end
                    terminated[c]=flip || error;
                    flips=flips+flip; errs=errs+error;
                    occupied[j]=1;
                    delay[j]=(kind==1 || kind==7 || kind==8) ? 0 : (rng >> (j*4+10)) & 3;
                    if (kind==9 && c==63 && req_write[j]) begin
                        delay[j]=41;
                        wait_bank=j;
                    end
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
            descriptor=cmd_base; count=cmd_beats;
            cmd_valid=1; tick();
            // Hold a different invalid descriptor behind the active command.
            descriptor=38'd3; count=0;
            drain=kind!=10; done_ready=kind==10; #1;
            if (kind==0 || kind==5 || kind==6 || kind==7) begin
                case (kind)
                    0: begin
                        while (!occupied) step();
                        if (occupied !== 3'b110 || held !== 3'b001) $fatal(1,"reset setup");
                    end
                    5: repeat (2) step();
                    6: repeat (8) step();
                    7: begin
                        repeat (11) step();
                        if (responses!=3 || req_valid !== 7) $fatal(1,"refill setup");
                    end
                endcase
                reset=1; #1;
                if ({req_valid,rsp_ready,cmd_ready,drained} !== 0) $fatal(1,"reset gating");
                tick(); reset=0; #1;
                if ({drained,done_valid,req_valid,rsp_ready} !== 8'h80) $fatal(1,"reset cancellation");
            end else begin
                while (done_valid !== 1) step();
                if (occupied || held || req_valid || reads+writes!=responses) $fatal(1,"undrained");
                if (kind==9 && (write_stalls!=219 || last_waits!=41)) $fatal(1,"missing write hazard");
                if (terminated !== expected_failed) $fatal(1,"injection coverage");
                if ({status,failed} !== {expected_status,expected_failed}) $fatal(1,"completion mismatch");
                if (cmd_ready !== 0 || drained !== 0) $fatal(1,"premature admission");
                if (kind!=10) repeat (4) begin
                    if ({done_valid,status,failed} !== {1'b1,expected_status,expected_failed} ||
                        cmd_ready || drained || req_valid) $fatal(1,"completion stability");
                    tick();
                end
                if (kind!=4) for (i=0; i<64; i=i+1) begin
                    if (ram[i*32+31] !== ((expected_failed[i] && kind!=9) ? 64'hcccccccccccccccc : expected[i]))
                        $fatal(1,"store integrity core=%0d",i);
                    if (seen[i] != ((kind==3 && i==5) ? 2 : ((kind==3 && i==63) || kind==8) ? 1 : cmd_beats))
                        $fatal(1,"missed work");
                end
                if (kind==11) reset=1;
                else done_ready=1;
                tick(); reset=0; done_ready=0; #1;
                if (kind==10) begin
                    if ({drained,cmd_ready,done_valid} !== 3'b010) $fatal(1,"eager ack");
                end else if ({drained,cmd_ready,done_valid} !== 3'b100) $fatal(1,"drain ack");
            end
            // A reset cancels both sides. Otherwise accept the pending
            // descriptor on the very next available edge and reject it.
            if (kind!=0 && kind!=5 && kind!=6 && kind!=7 && kind!=11) begin
                drain=0; #1;
                if ({cmd_ready,drained,done_valid,req_valid,rsp_ready} !== 9'h100)
                    $fatal(1,"descriptor admission");
                tick(); cmd_valid=0; #1;
                if ({done_valid,cmd_ready,status,failed,req_valid,rsp_ready} !==
                    {1'b1,1'b0,2'd1,64'd0,6'd0}) $fatal(1,"descriptor rejection");
                done_ready=1; tick(); done_ready=0; #1;
                if ({cmd_ready,drained,done_valid,req_valid,rsp_ready} !== 9'h100)
                    $fatal(1,"descriptor cleanup");
            end
            $display("PASS id=%0d cycles=%0d reads=%0d writes=%0d peak=%0d stalls=%0d waits=%0d replies=%0d parity_faults=%0d bank_faults=%0d write_hold=%0d final_delay=%0d",
                     id,cycles,reads,writes,peak,stalls,blocked,responses,flips,errs,write_stalls,last_waits);
            cmd_valid=0; drain=0;
        end
        $fclose(file);
        $finish;
    end
endmodule
