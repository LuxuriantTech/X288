`timescale 1ns/1ps
module tb_commit;
    reg [3:0] width,remaining,want_n;
    reg [125:0] proposals;
    reg [143:0] predictions,want;
    reg expected_error;
    wire [3:0] count;
    wire [7:0] valid;
    wire [143:0] committed;
    wire fault;
    integer file,status,rows;
    x288_commit dut(width,remaining,proposals,predictions,valid,count,committed,fault);
    initial begin
        file=$fopen("vectors.txt","r");
        if(!file) $fatal(1,"No vectors");
        rows=0;
        while (!$feof(file)) begin
            status=$fscanf(file,"%d %d %h %h %d %h %d\n",width,remaining,proposals,predictions,want_n,want,expected_error);
            if(status!=7) $fatal(1,"Malformed vector");
            #1;
            if(count!==want_n || valid!==((1 << want_n)-1) || committed!==want || fault!==expected_error)
                $fatal(1,"Incorrect response at %d",rows);
            rows=rows+1;
        end
        $display("PASS %d",rows);
        $finish;
    end
endmodule

