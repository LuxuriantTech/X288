`timescale 1ns/10ps
module tb_bank #(parameter FAIR = 1);
    reg clk, reset;
    reg [2:0] req_valid, req_write;
    reg [26:0] req_addr;
    reg [95:0] req_wdata;
    wire [2:0] req_ready, rsp_valid;
    wire [31:0] rsp_data;
    m12_bank #(.FAIR(FAIR)) dut (.*);

    integer file, count, cycles, lane, fields;
    reg [2:0] expected, previous;
    reg [31:0] data, prior_data;
    reg write_access;

    task automatic check_response(input [2:0] owner, input [31:0] value);
        if (rsp_valid !== owner || rsp_data !== value)
            $fatal(1, "FAIR=%0d cycle=%0d clk=%b response=%b/%h expected=%b/%h",
                   FAIR, count, clk, rsp_valid, rsp_data, owner, value);
    endtask

    initial begin
        clk = 0;
        previous = 0;
        prior_data = 0;
        file = $fopen("vectors.txt", "r");
        if (!file || !$value$plusargs("cycles=%d", cycles) || cycles < 1)
            $fatal(1, "missing vectors or cycle count");
        for (count = 0; count < cycles; count = count + 1) begin
            fields = $fscanf(file, "%h %h %h %h %h %h %h\n",
                             reset, req_valid, req_write, req_addr, req_wdata, expected, data);
            if (fields != 7) $fatal(1, "bad record %0d", count);
            #2;
            if (req_ready !== expected)
                $fatal(1, "FAIR=%0d cycle=%0d valid=%b ready=%b expected=%b",
                       FAIR, count, req_valid, req_ready, expected);
            // Changing the next request must not change the preceding response.
            if (reset) check_response(0, 0);
            else check_response(previous, prior_data);
            lane = expected[0] ? 0 : expected[1] ? 1 : 2;
            write_access = |(expected & req_write);
            if (dut.u_sram.A_MEN !== (|expected) ||
                dut.u_sram.A_WEN !== write_access ||
                dut.u_sram.A_REN !== ((|expected) && !write_access) ||
                dut.u_sram.A_BIST_EN !== 1'b0 || dut.u_sram.A_DLY !== 1'b1)
                $fatal(1, "macro control mismatch at cycle %0d", count);
            if (expected && dut.u_sram.A_ADDR !== req_addr[lane*9 +: 9])
                $fatal(1, "macro address mismatch at cycle %0d", count);
            if (write_access && (dut.u_sram.A_DIN !== req_wdata[lane*32 +: 32] ||
                                 dut.u_sram.A_BM !== 32'hffffffff))
                $fatal(1, "macro write mismatch at cycle %0d", count);
            #3 clk = 1;
            #2 check_response(expected, data);
            previous = expected;
            prior_data = data;
            #3 clk = 0;
        end
        if ($fgetc(file) != -1) $fatal(1, "extra vector data");
        $fclose(file);
        $display("PASS m12_bank FAIR=%0d cycles=%0d", FAIR, cycles);
        $finish;
    end
endmodule
