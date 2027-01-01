// Compare every externally observable transfer and every stalled offer against
// an independent, precomputed CPU trace. Payloads on invalid buses are ignored.
module tb_fabric;
    reg clk, reset;
    reg [3:0] req_valid, req_write, rsp_ready;
    reg [163:0] req_addr;
    reg [255:0] req_wdata;
    reg [11:0] bank_ready, ret_valid, ret_error;
    reg [767:0] ret_rdata;
    wire [3:0] req_ready, rsp_valid, rsp_error;
    wire [255:0] rsp_rdata;
    wire [11:0] bank_valid, bank_write, ret_ready;
    wire [431:0] bank_addr;
    wire [767:0] bank_wdata;
    m12_fabric dut (.*);
    reg [3:0] expected_ready, expected_rsp, expected_error;
    reg [255:0] expected_data;
    reg [11:0] expected_valid, expected_write, expected_ret;
    reg [431:0] expected_addr;
    reg [767:0] expected_wdata;
    reg [40:0] byte_address;
    wire legal;
    wire [3:0] bank;
    wire [35:0] local_byte;
    reg expected_legal;
    reg [3:0] expected_bank;
    reg [35:0] expected_local;
    m12_map map(byte_address, legal, bank, local_byte);
    integer f, n, p, k, mappings, cycles;
    initial begin
        clk = 0;
        reset = 1;
        mappings = 0;
        cycles = 0;
        f = $fopen("map.txt", "r");
        if (!f) $fatal(1,"no map");
        while (!$feof(f)) begin
            n = $fscanf(f,"%h %h %h %h\n",byte_address,expected_legal,expected_bank,expected_local);
            if (n != 4) $fatal(1, "bad map vector");
            #1;
            if (legal !== expected_legal || (legal && (bank !== expected_bank ||
                local_byte !== expected_local))) $fatal(1, "map mismatch at %h",byte_address);
            mappings = mappings+1;
        end
        $fclose(f);
        f = $fopen("trace.txt", "r");
        if (!f) $fatal(1, "no trace");
        while (!$feof(f)) begin
            n = $fscanf(f,"%h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h %h\n",
                reset,req_valid,req_write,req_addr,req_wdata,rsp_ready,bank_ready,ret_valid,
                ret_error,ret_rdata,expected_ready,expected_rsp,expected_error,expected_data,
                expected_valid,expected_write,expected_addr,expected_wdata,expected_ret);
            if (n != 19) $fatal(1, "bad trace");
            #2;
            if ({req_ready,rsp_valid,bank_valid,ret_ready} !==
                {expected_ready,expected_rsp,expected_valid,expected_ret})
                $fatal(1,"handshake cycle %0d actual=%h expected=%h",cycles,
                    {req_ready,rsp_valid,bank_valid,ret_ready},
                    {expected_ready,expected_rsp,expected_valid,expected_ret});
            for (p=0; p<4; p=p+1)
                if (rsp_valid[p] && (rsp_error[p] !== expected_error[p] ||
                    rsp_rdata[p*64 +: 64] !== expected_data[p*64 +: 64]))
                    $fatal(1,"response port %0d cycle %0d",p,cycles);
            for (k=0; k<12; k=k+1)
                if (bank_valid[k] && (bank_write[k] !== expected_write[k] ||
                    bank_addr[k*36 +: 36] !== expected_addr[k*36 +: 36] ||
                    bank_wdata[k*64 +: 64] !== expected_wdata[k*64 +: 64]))
                    $fatal(1,"request bank %0d cycle %0d",k,cycles);
            #2; clk=1; #2; clk=0;
            cycles=cycles+1;
        end
        $fclose(f);
        $display("PASS mappings=%0d cycles=%0d", mappings, cycles);
        $finish;
    end
endmodule
