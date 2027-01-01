// Interactive simulation peer. Host may supply features or gradients, never weights.
module tb_learn;
    `include "layout.svh"
    reg clk=0, reset=1;
    reg [3:0] cmd_valid=0, done_ready=15;
    reg [7:0] cmd_op;
    reg [163:0] cmd_a, cmd_b, cmd_dst;
    reg [63:0] cmd_beats={4{16'd1}}, cmd_scale={4{16'd1}};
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

    // Per row: weight, host input, prediction. A full physical key selects a cell.
    reg [81:0] layout [0:11];
    reg [63:0] memory [0:11], host [0:3];
    integer op, count, i, j, cycles=0, commands=0, reads=0, writes=0, contended=0;
    integer cell_index, pending_index, delay, n;
    reg busy=0, pending_write;
    reg [63:0] pending_value;
    reg [3:0] completed, accepted, retiring;
    task pulse;
        begin #1; clk=1; #2; clk=0; #2; end
    endtask
    initial begin
        $readmemh("cells.hex",layout);
        for (i=0;i<12;i=i+1) memory[i]=0;
        pulse(); reset=0; #1;
        forever begin
            count=$fscanf(32'h80000000,"%d %h %h %h %h",op,host[0],host[1],host[2],host[3]);
            if (count!=5) $fatal(1,"bad host message");
            if (op==2) begin
                $display("TOTAL %0d %0d %0d %0d %0d",commands,cycles,reads,writes,contended);
                $fflush(); $finish;
            end
            if (op<0 || op>1 || busy || cmd_ready!==4'hf) $fatal(1,"bad phase");
            for (i=0;i<4;i=i+1) begin
                memory[3*i+1]=host[i];
                cmd_op[2*i +: 2]=op;
                cmd_a[41*i +: 41]=layout[3*i][81:41];
                cmd_b[41*i +: 41]=layout[3*i+1][81:41];
                cmd_dst[41*i +: 41]=layout[3*i+(op==0 ? 2 : 0)][81:41];
            end
            cmd_valid=15; completed=0; n=0;
            while (completed!=15) begin
                n=n+1; cycles=cycles+1;
                if (n>300) $fatal(1,"timeout");
                req_ready=(cycles%4!=0);
                rsp_valid=busy && delay==0;
                rsp_rdata=busy ? pending_value : 0;
                #2;
                accepted=cmd_valid & cmd_ready;
                retiring=done_valid & done_ready;
                if ((n==1 && accepted!==15) || status!==0 || (completed & retiring)!=0)
                    $fatal(1,"failed simultaneous descriptor or completion");
                if (busy) begin
                    if (req_valid || !rsp_ready) $fatal(1,"bad pending owner");
                    if (rsp_valid) begin
                        if (pending_write) memory[pending_index]=pending_value;
                        busy=0;
                    end else delay=delay-1;
                end else if (req_valid && req_ready) begin
                    cell_index=-1;
                    for (j=0;j<12;j=j+1)
                        if (layout[j][40:0]==={req_stack,req_local}) cell_index=j;
                    if (cell_index<0 || cell_index/3!=req_core || layout[cell_index][81:41]!==req_addr)
                        $fatal(1,"wrong physical destination");
                    if ((dut.ask & (dut.ask-1))!=0) contended=contended+1;
                    if (req_write) begin
                        writes=writes+1;
                        if (cell_index%3!=(op==0 ? 2 : 0)) $fatal(1,"unexpected write");
                    end else reads=reads+1;
                    pending_write=req_write; pending_index=cell_index;
                    pending_value=req_write ? req_wdata : memory[cell_index];
                    busy=1; delay=cycles%3;
                end
                pulse();
                cmd_valid=cmd_valid & ~accepted;
                completed=completed | retiring;
            end
            commands=commands+4;
            if (op==0)
                $display("DOT %h %h %h %h",memory[2],memory[5],memory[8],memory[11]);
            else
                $display("WEIGHTS %h %h %h %h",memory[0],memory[3],memory[6],memory[9]);
            $fflush();
        end
    end
endmodule
