`timescale 1ns/1ps
// Check every public transfer. The sole hierarchical access injects faults.
module tb #(parameter XOR_BANK = 0);
    reg clk;
    reg [235:0] stimulus;
    reg [44:0] injection;
    reg [174:0] expected;
    wire reset;
    wire [4:0] req_valid, req_write, req_ready, rsp_valid, rsp_ready, rsp_error;
    wire [59:0] req_addr;
    wire [159:0] req_wdata, rsp_rdata;
    assign {reset, req_valid, req_write, req_addr, req_wdata, rsp_ready} = stimulus;
    m12_sram #(.XOR_BANK(XOR_BANK)) dut(.*);

    integer f, n, cycle, p, accepted, retired;
    reg [9:0] row;
    reg [32:0] flip;
    initial begin
        clk=0; cycle=0; accepted=0; retired=0;
        f=$fopen("vectors.txt","r");
        if (!f) $fatal(1,"cannot read vectors");
        while (!$feof(f)) begin
            n=$fscanf(f,"%h %h %h\n",stimulus,injection,expected);
            if (n!=3) $fatal(1,"bad vector at %0d",cycle);
            {row,flip}=injection[42:0];
            if (|flip) case (injection[44:43])
                0: dut.banks[0].mem[row] = dut.banks[0].mem[row] ^ flip;
                1: dut.banks[1].mem[row] = dut.banks[1].mem[row] ^ flip;
                2: dut.banks[2].mem[row] = dut.banks[2].mem[row] ^ flip;
                3: dut.banks[3].mem[row] = dut.banks[3].mem[row] ^ flip;
            endcase
            #4;
            if (req_ready!==expected[174:170])
                $fatal(1,"grant mismatch cycle=%0d got=%b want=%b",cycle,req_ready,expected[174:170]);
            if (rsp_valid!==expected[169:165])
                $fatal(1,"valid mismatch cycle=%0d got=%b want=%b",cycle,rsp_valid,expected[169:165]);
            for (p=0; p<5; p=p+1) begin
                if (rsp_valid[p] && rsp_error[p]!==expected[160+p])
                    $fatal(1,"error mismatch cycle=%0d port=%0d",cycle,p);
                if (rsp_valid[p] && rsp_rdata[p*32+:32]!==expected[p*32+:32])
                    $fatal(1,"data mismatch cycle=%0d port=%0d got=%h want=%h",
                        cycle,p,rsp_rdata[p*32+:32],expected[p*32+:32]);
                if (req_valid[p] && req_ready[p]) accepted=accepted+1;
                if (rsp_valid[p] && rsp_ready[p]) retired=retired+1;
            end
            #1; clk=1; #5; clk=0;
            cycle=cycle+1;
        end
        $fclose(f);
        $display("PASS cycles=%0d accepted=%0d retired=%0d",cycle,accepted,retired);
        $finish;
    end
endmodule
