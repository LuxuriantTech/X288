// SPDX-License-Identifier: Apache-2.0
// R6 single-island host path, including the functional SRAM models.
`timescale 1ns/10ps
module tb_reference #(parameter integer WORDS = 2112);
    reg clk = 0, reset = 1, req_valid = 0;
    reg [2:0] req_op;
    reg [11:0] req_addr;
    reg [79:0] req_payload;
    wire req_ready, rsp_valid;
    wire [1:0] rsp_code;
    wire [31:0] rsp_data;
    m12_fabric #(.ISLANDS(1)) dut (
        .clk(clk), .reset(reset), .req_valid(req_valid), .req_ready(req_ready),
        .req_op(req_op), .req_mask(32'd1), .req_source(5'd0),
        .req_addr(req_addr), .req_dest(12'd0), .req_payload(req_payload),
        .req_last(1'b0), .rsp_valid(rsp_valid), .rsp_ready(1'b1),
        .rsp_code(rsp_code), .rsp_data(rsp_data)
    );
    reg [31:0] words [0:WORDS-1];
    integer cycles = 0, base, i, start_cycle, op;
    always #5 clk = ~clk;
    always @(posedge clk) begin
        cycles = cycles + 1;
        if (cycles > 50000) $fatal(1, "R6 timeout");
    end
    initial begin
        $readmemh("words.hex", words);
        repeat (3) @(negedge clk);
        reset = 0;
        @(negedge clk);
        for (op = 0; op <= 1; op = op + 1) begin
            base = cycles;
            req_op = op;
            for (i = 0; i < WORDS; i = i + 1) begin
                start_cycle = cycles;
                req_addr = i;
                req_payload = op ? 80'd0 : {48'd0, words[i]};
                req_valid = 1;
                @(posedge clk);
                while (req_ready !== 1) @(posedge clk);
                @(negedge clk);
                req_valid = 0;
                @(posedge clk);
                while (rsp_valid !== 1) @(posedge clk);
                if (rsp_code !== 0 || rsp_data !== (op ? words[i] : 32'd0))
                    $fatal(1, "R6 response op=%0d addr=%0d code=%b data=%h", op, i, rsp_code, rsp_data);
                @(negedge clk);
                if (cycles - start_cycle != 5)
                    $fatal(1, "R6 latency op=%0d addr=%0d cycles=%0d", op, i, cycles - start_cycle);
            end
            $display("REFERENCE %0d %0d %0d", op, i, cycles - base);
        end
        $finish;
    end
endmodule
