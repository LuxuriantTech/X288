`timescale 1ns/10ps
module tb #(parameter PORTS=9, XOR_BANK=0);
    reg clk=0, reset;
    reg [PORTS-1:0] req_valid, req_write, rsp_ready, expected_grant;
    reg [12*PORTS-1:0] req_addr;
    reg [32*PORTS-1:0] req_wdata;
    wire [PORTS-1:0] req_ready, rsp_valid, rsp_error;
    wire [32*PORTS-1:0] rsp_rdata;
    m12_sram #(.PORTS(PORTS), .XOR_BANK(XOR_BANK)) dut (
        .clk(clk), .reset(reset), .req_valid(req_valid), .req_write(req_write),
        .req_addr(req_addr), .req_wdata(req_wdata), .req_ready(req_ready),
        .rsp_valid(rsp_valid), .rsp_error(rsp_error), .rsp_rdata(rsp_rdata),
        .rsp_ready(rsp_ready)
    );

    reg [PORTS-1:0] before_valid=0, after_valid;
    reg [33*PORTS-1:0] before_payload, after_payload;
    reg [7:0] active, writing;
    reg [71:0] rows;
    reg [63:0] parity;
    reg inject=0;
    reg [2:0] fault_bank;
    reg [8:0] fault_row;
    reg [39:0] fault_mask;
    integer cycle=0, fd, fields;

    // Sample the physical macro inputs independently of the return path.
    // Faults alter the actual vendor model storage between clock edges.
    genvar b;
    generate for (b=0; b<8; b=b+1) begin: monitor
        always @(posedge inject)
            if (fault_bank==b) begin
                dut.banks[b].u_data.i_SRAM_1P_behavioral_bm_bist.memory[fault_row] =
                    dut.banks[b].u_data.i_SRAM_1P_behavioral_bm_bist.memory[fault_row] ^ fault_mask[31:0];
                dut.banks[b].u_parity.i_SRAM_1P_behavioral_bm_bist.memory[fault_row] =
                    dut.banks[b].u_parity.i_SRAM_1P_behavioral_bm_bist.memory[fault_row] ^ fault_mask[39:32];
            end
        always @(posedge clk) begin
            if ({dut.banks[b].u_data.A_MEN, dut.banks[b].u_data.A_WEN, dut.banks[b].u_data.A_REN}
                !== {active[b], writing[b], active[b] & ~writing[b]} ||
                {dut.banks[b].u_parity.A_MEN, dut.banks[b].u_parity.A_WEN, dut.banks[b].u_parity.A_REN}
                !== {active[b], writing[b], active[b] & ~writing[b]})
                $fatal(1,"enable cycle %0d bank %0d",cycle,b);
            if (active[b] && (dut.banks[b].u_data.A_ADDR !== rows[9*b +: 9] ||
                              dut.banks[b].u_parity.A_ADDR !== rows[9*b +: 9]))
                $fatal(1,"row cycle %0d bank %0d",cycle,b);
            if (writing[b] && dut.banks[b].u_parity.A_DIN !== parity[8*b +: 8])
                $fatal(1,"parity cycle %0d bank %0d",cycle,b);
        end
    end endgenerate

    task automatic check_rsp(input [PORTS-1:0] valid,
                             input [33*PORTS-1:0] payload);
        integer i;
        begin
            if (rsp_valid !== valid)
                $fatal(1,"valid cycle %0d clk %b got %h expected %h",cycle,clk,rsp_valid,valid);
            for (i=0;i<PORTS;i=i+1)
                if (valid[i] && {rsp_error[i], rsp_rdata[32*i +: 32]} !== payload[33*i +: 33])
                    $fatal(1,"reply cycle %0d clk %b port %0d got %h expected %h",
                           cycle,clk,i,{rsp_error[i],rsp_rdata[32*i +: 32]},payload[33*i +: 33]);
        end
    endtask

    initial begin
        fd=$fopen("vectors.hex","r");
        if (!fd) $fatal(1,"missing vectors");
        while (!$feof(fd)) begin
            fields=$fscanf(fd,"%h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h\n",
                reset, req_valid, req_write, req_addr, req_wdata, rsp_ready, expected_grant,
                after_valid, after_payload, active, writing, rows, parity,
                fault_bank, fault_row, fault_mask);
            if (fields!=16) $fatal(1,"bad vector at cycle %0d",cycle);
            if (|fault_mask) inject=1;
            #2;
            inject=0;
            if (req_ready !== expected_grant)
                $fatal(1,"grant cycle %0d got %h expected %h",cycle,req_ready,expected_grant);
            check_rsp(reset ? {PORTS{1'b0}} : before_valid, before_payload);
            #3 clk=1;
            #2 check_rsp(after_valid, after_payload);
            before_valid=after_valid;
            before_payload=after_payload;
            #3 clk=0;
            cycle=cycle+1;
        end
        $fclose(fd);
        $display("PASS ports=%0d xor=%0d cycles=%0d",PORTS,XOR_BANK,cycle);
        $finish;
    end
endmodule
