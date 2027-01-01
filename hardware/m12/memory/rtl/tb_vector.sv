// Cycle driver for the independent, seed-generated command and transfer oracle.
// Memory is sparse by construction. Full tags detect unintended index aliases.
module tb_vector;
    parameter integer S=3, C=48;
    reg clk=0, reset=1;
    always #5 clk = ~clk;
    reg cmd_valid=0, done_ready=0, req_ready=0, rsp_valid=0, rsp_error=0;
    reg [1:0] cmd_op;
    reg [40:0] cmd_a, cmd_b, cmd_dst;
    reg [15:0] cmd_beats;
    reg signed [15:0] cmd_scale;
    reg [63:0] rsp_rdata;
    wire cmd_ready, done_valid, req_valid, req_write, rsp_ready;
    wire [1:0] status;
    wire [40:0] req_addr;
    wire [4:0] req_stack;
    wire [35:0] req_local;
    wire [63:0] req_wdata;
    x288_vector #(.S(S), .C(C)) dut(.*);

    reg [40:0] map_addr;
    wire [4:0] map_stack;
    wire [35:0] map_offset;
    wire [1:0] map_q;
    wire map_ok;
    x288_hbm_map #(.S(S), .C(C)) mapper(
        .addr(map_addr), .stack(map_stack), .local_byte(map_offset),
        .quadrant(map_q), .legal(map_ok)
    );

    reg [63:0] ram [0:65535];
    reg [40:0] tags [0:65535];
    integer fd, rc, action, delay_req, delay_rsp, delay_done, expected, ptr;
    integer commands=0, transfers=0, checks=0, stalls=0, finishes=0, resets=0;
    integer cycles=0, waits=0, writes=0, reads=0, rejected=0, faults=0;
    reg [40:0] addr;
    reg [35:0] off;
    reg [4:0] stack;
    reg [63:0] data;
    reg write_op, fail_op, ok;
    reg [63:0] held;
    always @(posedge clk) begin
        cycles <= cycles + 1;
        if (cycles > 2000000) $fatal(1,"timeout");
        if (reset && (req_valid || cmd_ready || done_valid || rsp_ready))
            $fatal(1,"handshake during reset");
        if (!reset && (req_valid + done_valid + rsp_ready + cmd_ready > 1))
            $fatal(1,"incompatible channels");
    end

    task tick;
        begin @(posedge clk); #1; end
    endtask
    task check_request;
        begin
            if (req_valid !== 1 || req_write !== write_op || req_addr !== addr ||
                    req_stack !== stack || req_local !== off || req_wdata !== held ||
                    (write_op && req_wdata !== data))
                $fatal(1,"transfer %0d addr=%h expected=%h got=%h expected_data=%h",
                       transfers, req_addr, addr, req_wdata, data);
        end
    endtask
    task wait_request;
        begin
            while (req_valid !== 1) begin
                if (done_valid || cmd_ready || rsp_ready) $fatal(1,"expected request");
                tick;
            end
        end
    endtask
    initial begin
        fd = $fopen("vectors.txt","r");
        if (!fd) $fatal(1,"missing vectors");
        tick; reset=0; #1;
        forever begin
            rc=$fscanf(fd,"%d",action);
            if (rc != 1) $fatal(1,"missing terminal marker");
            case (action)
            0: begin // independent byte mapping
                rc=$fscanf(fd,"%h %h %h %h",map_addr,ok,stack,off); #1;
                if (rc!=4 || map_ok!==ok || (ok && (map_q!==map_addr[22:21] ||
                        stack!==map_stack || off!==map_offset)))
                    $fatal(1,"mapper at %h",map_addr);
                checks=checks+1;
            end
            1: begin // preload
                rc=$fscanf(fd,"%h %h",addr,data);
                if (rc!=2) $fatal(1,"preload");
                tags[addr[18:3]]=addr;
                ram[addr[18:3]]=data;
            end
            2: begin // issue a descriptor, then poison the host inputs
                @(negedge clk);
                rc=$fscanf(fd,"%h %h %h %h %h %h",cmd_op,cmd_a,cmd_b,cmd_dst,cmd_beats,cmd_scale);
                if (rc!=6 || cmd_ready !== 1) $fatal(1,"command rejected");
                cmd_valid=1; tick; cmd_valid=0;
                cmd_op='x; cmd_a='x; cmd_b='x; cmd_dst='x; cmd_beats='x; cmd_scale='x;
                commands=commands+1;
            end
            3: begin // require the exact transfer before replying from RAM
                rc=$fscanf(fd,"%h %h %h %h %h %h %d %d",
                           write_op,addr,stack,off,data,fail_op,delay_req,delay_rsp);
                if (rc!=8) $fatal(1,"transfer vector");
                wait_request;
                held=req_wdata;
                repeat(delay_req) begin check_request; tick; stalls=stalls+1; end
                check_request;
                req_ready=1; tick; req_ready=0;
                ptr=addr[18:3];
                if (!write_op && (tags[ptr] !== addr || ram[ptr] !== data))
                    $fatal(1,"uninitialized or incorrect read at %h",addr);
                repeat(delay_rsp) begin
                    if (rsp_ready!==1) $fatal(1,"lost outstanding transaction");
                    tick; waits=waits+1;
                end
                if (rsp_ready!==1) $fatal(1,"response not accepted");
                rsp_valid=1; rsp_error=fail_op; rsp_rdata=write_op ? 'x : ram[ptr];
                tick; rsp_valid=0; rsp_error=0; rsp_rdata='x;
                if (write_op && !fail_op) begin tags[ptr]=addr; ram[ptr]=data; end
                transfers=transfers+1;
                if (write_op) writes=writes+1; else reads=reads+1;
            end
            4: begin // completion backpressure
                rc=$fscanf(fd,"%d %d",expected,delay_done);
                if (rc!=2) $fatal(1,"completion vector");
                repeat(delay_done) begin
                    if (done_valid!==1 || status!==expected[1:0]) $fatal(1,"lost completion");
                    tick;
                end
                if (done_valid!==1 || status!==expected[1:0]) $fatal(1,"wrong status");
                done_ready=1; tick; done_ready=0;
                if (cmd_ready!==1) $fatal(1,"missing idle");
                finishes=finishes+1;
                if (expected==1) rejected=rejected+1;
                if (expected==2) faults=faults+1;
            end
            5: begin // abort a stalled or accepted read, or a held completion
                rc=$fscanf(fd,"%d",expected);
                if (rc!=1) $fatal(1,"reset vector");
                if (expected<2) begin
                    wait_request;
                    if (req_write) $fatal(1,"expected read");
                    req_ready=expected[0]; tick; req_ready=0;
                    if (expected==1 && !rsp_ready) $fatal(1,"expected outstanding read");
                end else if (!done_valid) $fatal(1,"expected completion");
                reset=1; tick; reset=0; tick;
                if (cmd_ready!==1) $fatal(1,"reset failed");
                resets=resets+1;
            end
            6: begin
                rc=$fscanf(fd,"%h %h",addr,data);
                if (rc!=2 || tags[addr[18:3]] !== addr || ram[addr[18:3]] !== data)
                    $fatal(1,"final RAM at %h",addr);
            end
            9: begin
                if (!cmd_ready || !stalls || !waits || !writes || resets!=3 ||
                    commands!=finishes+resets || !faults || !rejected)
                    $fatal(1,"coverage");
                $display("PASS commands=%0d completions=%0d transfers=%0d reads=%0d writes=%0d mapped=%0d request_stalls=%0d response_waits=%0d invalid=%0d faults=%0d aborts=%0d",
                    commands,finishes,transfers,reads,writes,checks,stalls,waits,rejected,faults,resets);
                $fclose(fd); $finish;
            end
            default: $fatal(1,"bad action %d",action);
            endcase
        end
    end
endmodule
