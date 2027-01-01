// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/10ps
`default_nettype none
module tb;
    reg clk=0, reset=0, in_valid=0, is_soft=0, out_ready=0;
    reg [2:0] query=0;
    reg [255:0] row_data=0, expected;
    wire in_ready, out_valid;
    wire [255:0] out_data;
    m12_math dut(.*);
    always #5 clk=~clk;

    integer f, count, n, j, stall, latency, cancel_after;
    integer next_stall, next_cancel;
    reg [255:0] next_expected;
    task automatic fetch;
        begin
            if ($fscanf(f,"%d %d %d %d %h %h",is_soft,query,next_stall,next_cancel,
                        row_data,next_expected)!=6) $fatal(1,"malformed row");
        end
    endtask
    task automatic tick;
        begin @(posedge clk); #1; end
    endtask
    task automatic check_idle;
        begin
            if (in_ready!==1 || out_valid!==0) $fatal(1,"idle %0d",n);
        end
    endtask
    task automatic check_answer;
        begin
            if (in_ready!==0 || out_valid!==1 || out_data!==expected)
                $fatal(1,"output %0d: got %h want %h",n,out_data,expected);
        end
    endtask
    task automatic clear;
        begin
            reset=1;
            tick();
            if (in_ready!==0 || out_valid!==0) $fatal(1,"reset %0d",n);
            reset=0;
            in_valid=0;
            #1;
            check_idle();
        end
    endtask
    initial begin
        f=$fopen("rows.txt","r");
        if (!f || $fscanf(f,"%d",count)!=1) $fatal(1,"input");
        clear();
        fetch();
        for (n=0;n<count;n=n+1) begin
            check_idle();
            stall=next_stall;
            cancel_after=next_cancel;
            expected=next_expected;
            latency=is_soft ? 48 : 70;
            in_valid=1;
            out_ready=0;
            tick();
            // Hold the next request while this one runs and stalls.
            if (n+1<count) fetch();
            else in_valid=0;
            for (j=0; j<latency && j!=cancel_after; j=j+1) begin
                if (in_ready!==0 || out_valid!==0) $fatal(1,"busy %0d at %0d",n,j);
                out_ready=(j+n)%3!=0;
                tick();
            end
            out_ready=0;
            if (cancel_after>=0) begin
                if (cancel_after==latency) check_answer();
                clear();
            end else begin
                check_answer();
                repeat (stall) begin tick(); check_answer(); end
                out_ready=1;
                tick();
                check_idle();
                out_ready=0;
            end
        end
        $fclose(f);
        $display("PASS %0d",count);
        $finish;
    end
endmodule
`default_nettype wire
