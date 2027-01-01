module tb_feedback;
    reg clk,reset,in_valid,ready_ref,valid_ref;
    reg [1:0] stream_id,id_ref;
    reg [15:0] a,b;
    reg [31:0] value_ref;
    reg [3:0] flags_ref;
    wire in_ready,out_valid;
    wire [1:0] out_id;
    wire [31:0] result;
    wire [3:0] flags;
    m12_feedback dut(.*);
    integer f,n,cycle,checked;
    initial begin
        clk=0; cycle=0; checked=0;
        f=$fopen("feedback.txt","r");
        if (!f) $fatal(1,"no stimuli");
        while (!$feof(f)) begin
            n=$fscanf(f,"%h %h %h %h %h %h %h %h %h %h\n",
                reset,in_valid,stream_id,a,b,ready_ref,valid_ref,id_ref,value_ref,flags_ref);
            if (n!=10) $fatal(1,"stimulus");
            #1;
            if (in_ready!==ready_ref) $fatal(1,"ready at %0d",cycle);
            clk=1; #1;
            if (out_valid!==valid_ref) $fatal(1,"valid at %0d",cycle);
            if (valid_ref) begin
                if ({out_id,result,flags}!=={id_ref,value_ref,flags_ref})
                    $fatal(1,"feedback at %0d",cycle);
                checked=checked+1;
            end
            cycle=cycle+1; clk=0; #1;
        end
        $fclose(f);
        $display("PASS cycles=%0d checked=%0d",cycle,checked);
        $finish;
    end
endmodule
