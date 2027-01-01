// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/10ps
module tb_loader #(parameter integer WORDS = 2112);
    reg clk = 0, reset = 1, in_valid = 0, in_last = 0, wr_ready = 0;
    reg [31:0] in_data = 0;
    wire in_ready, wr_valid, done, fault;
    wire [11:0] wr_addr;
    wire [31:0] wr_data;
    m12_loader #(.WORDS(WORDS)) dut (.*);
    reg [31:0] words [0:WORDS-1];
    always #5 clk = ~clk;

    // At reset, offer traffic in both directions. Neither handshake may fire.
    task automatic restart;
        begin
            reset = 1; in_valid = 1; in_last = 1; wr_ready = 1;
            @(posedge clk);
            if ({in_ready, wr_valid} !== 2'b00) $fatal(1, "transfer in reset");
            @(negedge clk);
            if ({done, fault, wr_valid} !== 3'b000) $fatal(1, "reset state");
            reset = 0; in_valid = 0;
        end
    endtask

    // Compare each presented write (including every stalled cycle) against
    // the next uncommitted fixture word. The sender retains a blocked offer.
    task automatic trial(input integer mode);
        integer ticks, accepted, written, stalls, blocked, bubbles, tail;
        reg bad, held, aborting;
        begin
            restart();
            ticks = 0; accepted = 0; written = 0; stalls = 0; blocked = 0;
            bubbles = 0; tail = 0; bad = 0; held = 0; aborting = 0;
            while (!aborting && !bad && written < WORDS) begin
                if (ticks > WORDS*5) $fatal(1, "timeout mode=%0d", mode);
                if (!held) begin
                    in_valid = mode != 1 || (ticks%11 != 2 && ticks%11 != 3);
                    // Also offer an unwanted word immediately after the final input.
                    in_data = accepted < WORDS ? words[accepted] : 32'hdeadbeef;
                    in_last = (accepted == WORDS-1);
                    if ((mode == 2 && accepted == 0) || (mode == 3 && accepted == 63)
                        || (mode == 4 && accepted == WORDS-1)) in_last = !in_last;
                    if (!in_valid) in_last = 1;
                end
                wr_ready = mode != 1 || (ticks%7 > 1 && ticks%53 > 4);
                if (mode == 1 && accepted == WORDS && tail < 9) begin
                    wr_ready = 0; tail = tail + 1;
                end
                if ((mode == 5 && accepted == 22) || (mode == 6 && accepted == WORDS)) begin
                    wr_ready = 0; aborting = 1;
                end
                @(posedge clk);
                if ({done, fault} !== 2'b00) $fatal(1, "premature termination");
                if (wr_valid !== (accepted > written)) $fatal(1, "lost or extra write");
                if (wr_valid && (wr_addr !== written[11:0] || wr_data !== words[written]))
                    $fatal(1, "addr/data mismatch mode=%0d word=%0d", mode, written);
                if (wr_valid && !wr_ready) stalls = stalls + 1;
                if (wr_valid && wr_ready) written = written + 1;
                if (in_ready !== (accepted == written && accepted < WORDS))
                    $fatal(1, "unexpected input readiness mode=%0d", mode);
                held = in_valid && !in_ready;
                if (held) blocked = blocked + 1;
                if (!in_valid) bubbles = bubbles + 1;
                if (in_valid && in_ready) begin
                    bad = (in_last != (accepted == WORDS-1));
                    accepted = accepted + 1;
                end
                ticks = ticks + 1;
                @(negedge clk);
                if (done !== (written == WORDS) || fault !== bad)
                    $fatal(1, "status timing mode=%0d", mode);
            end
            $display("LOADER %0d %0d %0d %0d %0d %0d %0d %0d %0d",
                     mode, ticks, accepted, written, stalls, blocked, bubbles, done, fault);
            if (!aborting) begin
                in_valid = 1; in_data = 32'hdeadbeef; in_last = 0;
                repeat (8) begin
                    wr_ready = !wr_ready;
                    @(posedge clk);
                    if ({in_ready,wr_valid,done,fault} !== {2'b00,!bad,bad})
                        $fatal(1, "terminal state changed mode=%0d", mode);
                    @(negedge clk);
                end
            end
        end
    endtask

    initial begin
        $readmemh("words.hex", words);
        @(negedge clk);
        trial(0); // uninterrupted
        trial(2); // early last on first word
        trial(3); // early last at activation boundary
        trial(4); // missing last
        trial(5); // reset with a pending write
        trial(6); // reset with the final write pending
        trial(1); // recovery, bubbles and stalls including final write
        $finish;
    end
endmodule
