`timescale 1ns/1ps
// Only public pins are observed. Suitable for zero-delay gate replay too.
module tb;
    reg clk;
    reg [39:0] stimulus;
    reg [42:0] expected;
    wire reset, cmd_valid, cmd_parity, rsp_ready;
    wire [1:0] cmd_op, cmd_id;
    wire [15:0] cmd_a, cmd_b;
    assign {reset,cmd_valid,cmd_op,cmd_id,cmd_a,cmd_b,cmd_parity,rsp_ready} = stimulus;
    wire cmd_ready, rsp_valid;
    wire [1:0] rsp_op,rsp_id;
    wire [31:0] rsp_data;
    wire [4:0] rsp_flags;
    m12_core dut(.*);
    integer f, n, cycle, accepted, retired, held;
    reg [8*1024-1:0] path;
    initial begin
        clk=0; cycle=0; accepted=0; retired=0; held=0;
        if (!$value$plusargs("VECTORS=%s",path)) $fatal(1,"missing +VECTORS");
        f=$fopen(path,"r");
        if (!f) $fatal(1,"cannot read vectors");
        while (!$feof(f)) begin
            n=$fscanf(f,"%h %h\n",stimulus,expected);
            if (n!=2) $fatal(1,"bad vector at %0d",cycle);
            #4;
            if ({cmd_ready,rsp_valid}!==expected[42:41])
                $fatal(1,"control mismatch cycle=%0d got=%b expected=%b",cycle,
                    {cmd_ready,rsp_valid},expected[42:41]);
            if (rsp_valid && {rsp_op,rsp_id,rsp_data,rsp_flags}!==expected[40:0])
                $fatal(1,"payload mismatch cycle=%0d got=%h expected=%h",cycle,
                    {rsp_op,rsp_id,rsp_data,rsp_flags},expected[40:0]);
            if (cmd_valid && cmd_ready) accepted=accepted+1;
            if (rsp_valid && rsp_ready) retired=retired+1;
            if (rsp_valid && !rsp_ready) held=held+1;
            #1; clk=1; #5; clk=0;
            cycle=cycle+1;
        end
        $fclose(f);
        $display("PASS cycles=%0d accepted=%0d retired=%0d held=%0d",cycle,accepted,retired,held);
        $finish;
    end
endmodule
