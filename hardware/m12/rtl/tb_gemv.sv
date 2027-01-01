// A bounded, synchronous bank peer. No address truncation is permitted.
// Test modes: private input copies, serialized transport, shared input and faults.
module tb_gemv;
    reg clk, reset;
    reg [3:0] cmd_valid, done_ready;
    wire [3:0] cmd_ready, done_valid;
    reg [163:0] cmd_a, cmd_b, cmd_dst;
    reg [63:0] cmd_beats;
    wire [7:0] status;
    wire [11:0] bank_valid, bank_write, ret_ready;
    wire [431:0] bank_addr;
    wire [767:0] bank_wdata;
    reg [11:0] bank_ready, ret_valid, ret_error;
    reg [767:0] ret_rdata;
    m12_gemv dut (.*);
    reg [63:0] ram [0:12287];
    reg [3:0] check_bank [0:3];
    reg [35:0] check_addr [0:3];
    reg [63:0] check_data [0:3];
    integer mode, cycles, issued, peak, reads, writes, rows;
    integer k, j, s, slot, f, n, p, head;
    reg [35:0] off;
    reg [40:0] a, b, d;
    reg [15:0] beats;
    reg [63:0] word;
    reg [3:0] consumed;
    // Serialize across all banks with one global transaction in flight.
    // All modes have a one-cycle bank response latency.
    always @* begin
        bank_ready = 12'hfff;
        if (mode == 1) begin
            bank_ready = 0;
            if (!ret_valid)
                for (s=11; s>=0; s=s-1)
                    if (bank_valid[(head+s)%12]) bank_ready = 12'b1 << ((head+s)%12);
        end
    end

    always @(posedge clk) begin
        if (reset) begin
            head <= 0;
            ret_valid <= 0;
            ret_rdata <= 0;
            ret_error <= 0;
            cycles = 0; peak = 0; reads = 0; writes = 0;
        end else begin
            cycles = cycles + 1;
            if (cycles > 25000) $fatal(1,"timeout");
            issued = 0;
            for (j=0; j<12; j=j+1) begin
                if (ret_valid[j] && ret_ready[j]) ret_valid[j] <= 0;
                if (bank_valid[j] && bank_ready[j]) begin
                    if (ret_valid[j]) $fatal(1,"overlap");
                    if (bank_addr[36*j +: 36] >= 8192 || bank_addr[36*j +: 3] != 0)
                        $fatal(1,"out of RAM bounds");
                    slot = j*1024 + bank_addr[36*j +: 36]/8;
                    if ((^ram[slot]) === 1'bx) $fatal(1,"uninitialized memory");
                    head <= (j+1)%12;
                    ret_valid[j] <= 1;
                    ret_error[j] <= (mode == 3 && (j < 3 || bank_write[j]));
                    ret_rdata[j*64 +: 64] <= ram[slot];
                    issued = issued+1;
                    if (bank_write[j]) begin
                        if (mode != 3) ram[slot] <= bank_wdata[64*j +: 64];
                        writes = writes+1;
                    end else reads = reads+1;
                end
            end
            if (peak < issued) peak = issued;
        end
    end

    task step;
        begin #2; clk=1; #2; clk=0; #1; end
    endtask
    initial begin
        if (!$value$plusargs("mode=%d",mode)) $fatal(1,"missing mode");
        clk=0; reset=1; cmd_valid=0; done_ready=0; rows=0;
        f=$fopen("ram.txt","r");
        if (!f) $fatal(1,"no RAM input");
        while (!$feof(f)) begin
            n=$fscanf(f,"%h %h %h\n",k,off,word);
            if (n != 3 || k>=12 || off>=8192 || off%8) $fatal(1,"bad RAM input");
            ram[k*1024 + off/8]=word;
        end
        $fclose(f);
        step();
        reset=0;
        f=$fopen("cmd.txt","r");
        if (!f) $fatal(1,"no command input");
        while (!$feof(f)) begin
            for (p=0; p<4; p=p+1) begin
                n=$fscanf(f,"%h %h %h %h %h %h %h\n",a,b,d,beats,check_bank[p],check_addr[p],check_data[p]);
                if (n != 7) $fatal(1,"bad command");
                cmd_a[p*41 +: 41] = a;
                cmd_b[p*41 +: 41] = mode == 2 ? 4096 : b;
                cmd_dst[p*41 +: 41] = d;
                cmd_beats[p*16 +: 16] = beats;
            end
            // P0 read fault, P1 invalid source extent, P2 write fault, P3 misalignment.
            if (mode == 3) begin
                cmd_a[41 +: 41] = 41'd575999999992;
                cmd_dst[123 +: 41] = 1;
            end
            #1;
            if (cmd_ready !== 15) $fatal(1,"not idle");
            cmd_valid=15;
            step();
            cmd_valid=0;
            done_ready=15;
            consumed=0;
            while (consumed != 15) begin
                #1;
                for (p=0; p<4; p=p+1) if (done_valid[p]) begin
                    if (consumed[p]) $fatal(1,"duplicate completion");
                    if (status[p*2 +: 2] !== (mode == 3 ? (p%2 ? 1 : 2) : 0))
                        $fatal(1,"completion status port=%0d status=%h",p,status);
                    if (ram[check_bank[p]*1024 + check_addr[p]/8] !==
                        (mode == 3 ? 64'h5555555555555555 : check_data[p]))
                        $fatal(1,"wrong result row %0d",rows+p);
                end
                consumed = consumed | done_valid;
                step();
            end
            done_ready=0;
            rows=rows+4;
        end
        $fclose(f);
        if (mode == 3 && (reads != (rows/4)*129 || writes != rows/4)) $fatal(1,"fault traffic");
        $display("PASS mode=%0d rows=%0d cycles=%0d reads=%0d writes=%0d peak=%0d",
                 mode,rows,cycles,reads,writes,peak);
        $finish;
    end
endmodule


