module tb_array;
    reg clk = 0, reset = 1, in_valid = 0, in_first = 0, in_last = 0, out_ready = 0;
    reg [4095:0] in_a = 0, in_b = 0;
    wire in_ready, out_valid, out_fault;
    wire [8191:0] out_data;
    m12_array dut (.*);
    always #1 clk = ~clk;

    // Observe the IP's own acceptance signals, independent of the wrapper count.
    wire [255:0] dot, load;
    genvar i, j;
    generate
        for (i=0; i<32; i=i+1) begin : check_island
            for (j=0; j<8; j=j+1) begin : check_lane
                wire fire = dut.island[i].lane[j].core.accept;
                wire [1:0] op = dut.island[i].lane[j].core.cmd_op;
                assign dot[8*i+j] = fire && op == 2;
                assign load[8*i+j] = fire && op == 0;
            end
        end
    endgenerate
    integer cycles=0, dots=0, loads=0, blocked_in=0, blocked_out=0, replies=0;
    reg owed=0, held=0;
    reg [8192:0] saved;
    always @(posedge clk) begin
        cycles = cycles+1;
        if (cycles > 3000) $fatal(1,"timeout");
        if (reset) begin
            if ({in_ready,out_valid,|dot,|load} !== 4'd0) $fatal(1,"reset transfer");
            owed = 0;
            held = 0;
        end else begin
            if (dot !== {256{in_valid && in_ready}} || dot !== dut.dot_fire)
                $fatal(1,"DOT2 handshake mismatch");
            if (load !== 256'd0 && load !== {256{1'b1}}) $fatal(1,"partial load");
            if (|load) loads = loads+256;
            if (|dot) dots = dots+256;
            if (held && {out_valid,out_fault,out_data} !== {1'b1,saved})
                $fatal(1,"stalled output changed");
            if (out_valid && !owed) $fatal(1,"early or duplicate output");
            if (in_valid && in_ready && in_last) owed = 1;
            if (in_valid && !in_ready) blocked_in = blocked_in+1;
            held = out_valid && !out_ready;
            if (held) begin
                saved = {out_fault,out_data};
                blocked_out = blocked_out+1;
            end
            if (out_valid && out_ready) begin
                owed = 0;
                replies = replies+1;
                $display("RESULT %b %h",out_fault,out_data);
            end
        end
    end

    integer file, count, v, t, n, stall, abort_mode, gap, corrupt;
    initial begin
        file = $fopen("stimulus.txt","r");
        if (!file || $fscanf(file,"%d",count)!=1) $fatal(1,"missing stimulus");
        repeat (2) @(negedge clk);
        reset = 0;
        for (v=0; v<count; v=v+1) begin
            if ($fscanf(file,"%d %d %d",n,stall,abort_mode)!=3) $fatal(1,"header");
            for (t=0; t<n; t=t+1) begin
                if ($fscanf(file,"%d %d %d %h %h",gap,in_first,corrupt,in_a,in_b)!=5)
                    $fatal(1,"beat");
                repeat (gap) @(negedge clk);
                in_valid = 1;
                in_last = t == n-1 && abort_mode != 1;
                // Test-only injection into one R5 parity pin, on one DOT2.
                if (corrupt==0) force dut.island[31].lane[7].core.cmd_parity = 1'b0;
                if (corrupt==1) force dut.island[31].lane[7].core.cmd_parity = 1'b1;
                do @(posedge clk); while (!in_ready);
                @(negedge clk);
                if (corrupt!=2) release dut.island[31].lane[7].core.cmd_parity;
                in_valid = 0;
            end
            if (abort_mode != 1) begin
                out_ready = stall == 0;
                while (!out_valid) @(negedge clk);
                repeat (stall) @(negedge clk);
            end
            reset = abort_mode != 0;
            out_ready = !reset;
            @(negedge clk);
            reset = 0;
            out_ready = 0;
        end
        repeat (8) @(negedge clk);
        if (owed || out_valid) $fatal(1,"pending output");
        $display("PASS cycles=%0d dots=%0d loads=%0d blocked_in=%0d blocked_out=%0d replies=%0d",
                 cycles,dots,loads,blocked_in,blocked_out,replies);
        $finish;
    end
endmodule
