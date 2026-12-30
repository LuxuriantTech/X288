`timescale 1ns/1ps
`default_nettype none
module tb_w12;
    reg clk=0, rst, in_valid, out_ready;
    reg [1:0] kind;
    reg [511:0] beat;
    wire in_ready, out_valid, out_last, fault;
    wire [1023:0] expanded;
    reg [4:0] drive;
    reg [3:0] ctl;
    reg [1023:0] expected;
    integer file, count=0, outputs=0, fields;
    x288_w12 dut(.*);
    initial begin
        file=$fopen("trace.txt","r");
        if (!file) $fatal(1,"cannot read vectors");
        while (!$feof(file)) begin
            fields=$fscanf(file,"%h %h %h %h\n",drive,beat,ctl,expected);
            if(fields!=4) $fatal(1,"invalid trace at %0d",count);
            {rst,in_valid,kind,out_ready}=drive;
            #4;
            if({in_ready,out_valid}!==ctl[3:2]) $fatal(1,"handshake at %0d",count);
            if(!rst && fault!==ctl[1]) $fatal(1,"fault at %0d",count);
            if(out_valid && {out_last,expanded}!=={ctl[0],expected})
                $fatal(1,"word mismatch at %0d",count);
            if(out_valid && out_ready) outputs=outputs+1;
            #1 clk=1;
            #5 clk=0;
            count=count+1;
        end
        $fclose(file);
        $display("PASS cycles=%0d outputs=%0d",count,outputs);
        $finish;
    end
endmodule
`default_nettype wire
