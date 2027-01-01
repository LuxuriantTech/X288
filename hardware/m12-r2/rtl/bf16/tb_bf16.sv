module tb_bf16;
    reg clk, reset, in_valid;
    reg [15:0] a,b;
    reg [31:0] c;
    wire out_valid;
    wire [31:0] result;
    wire [3:0] flags;
    reg valid_ref;
    reg [31:0] out_ref;
    reg [3:0] flags_ref;
    integer file,n,cycle,checked;
    m12_bf16_mac dut (.*);
    initial begin
        clk=0; cycle=0; checked=0;
        file=$fopen("vectors.txt","r");
        if (!file) $fatal(1,"no stimuli");
        while (!$feof(file)) begin
            n=$fscanf(file,"%h %h %h %h %h %h %h %h\n",
                      reset,in_valid,a,b,c,valid_ref,out_ref,flags_ref);
            if (n!=8) $fatal(1,"bad stimulus");
            #1; clk=1; #1;
            if (out_valid !== valid_ref) $fatal(1,"valid mismatch cycle %0d",cycle);
            if (valid_ref) begin
                if ({flags,result} !== {flags_ref,out_ref})
                    $fatal(1,"arithmetic mismatch cycle %0d got %h/%h expected %h/%h",
                           cycle,result,flags,out_ref,flags_ref);
                checked=checked+1;
            end
            cycle=cycle+1;
            clk=0; #1;
        end
        $fclose(file);
        $display("PASS cycles=%0d checked=%0d",cycle,checked);
        $finish;
    end
endmodule
