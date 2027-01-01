// SPDX-License-Identifier: Apache-2.0
// Issue the same data and address streams as the first two simulator tiles.
`timescale 1ns/10ps
module tile;
    reg clk=0, reset=1, req_valid=0, req_last=0, rsp_ready=0;
    wire req_ready, rsp_valid;
    wire [1:0] rsp_code;
    wire [31:0] rsp_data;
    reg [2:0] req_op;
    reg [31:0] req_mask=1;
    reg [4:0] req_source=0;
    reg [11:0] req_addr, req_dest=0;
    reg [79:0] req_payload;
    m12_fabric #(.ISLANDS(1)) dut (.*);
    integer cycles=0;
    always #5 clk=~clk;
    always @(posedge clk) begin
        cycles=cycles+1;
        if (cycles>100000) $fatal(1,"timeout");
    end

    task automatic issue(input [2:0] op,input [11:0] a,input [79:0] v,
                         input last,input [31:0] answer);
        begin
            req_op=op; req_addr=a; req_payload=v; req_last=last; req_valid=1;
            @(posedge clk);
            while (req_ready!==1) @(posedge clk);
            @(negedge clk);
            req_valid=0;
            while (rsp_valid!==1) @(negedge clk);
            if (rsp_code!==0 || rsp_data!==answer)
                $fatal(1,"op=%d addr=%d status=%d got=%h want=%h",op,a,rsp_code,rsp_data,answer);
            rsp_ready=1;
            @(negedge clk);
            rsp_ready=0;
        end
    endtask
    integer fd,job,dot,pitch,part,base,lane,t,share,first,second,third;
    reg [31:0] x,w,expected;
    reg [7:0] flags;
    reg [11:0] a,b,d;
    initial begin
        fd=$fopen("vectors.txt","r");
        if (!fd) $fatal(1,"vectors");
        for (job=0;job<12;job=job+1) begin
            if ($fscanf(fd,"%d%d%d",dot,pitch,share)!=3) $fatal(1,"header");
            reset=1;
            repeat(3) @(negedge clk);
            reset=0;
            @(negedge clk);
            for (part=0;part<2;part=part+1) begin
                base=cycles;
                for (lane=0;lane<8;lane=lane+1)
                    for (t=0;t<32;t=t+1) begin
                        if ($fscanf(fd,"%h%h",x,w)!=2) $fatal(1,"operands");
                        if (!share || lane==0) issue(0,lane*pitch+64*t,x,0,0);
                        issue(0,lane*pitch+64*t+2048,w,0,0);
                    end
                first=cycles;
                flags=dot+2*part;
                for (lane=0;lane<8;lane=lane+1) begin
                    a=share?0:lane*pitch; b=lane*pitch+2048; d=lane*pitch+((pitch==1)?32:1);
                    issue(5,0,{flags,8'd64,8'd64,8'd32,12'd0,d,b,a},lane==7,0);
                end
                issue(6,0,0,0,0);
                second=cycles;
                for (lane=0;lane<8;lane=lane+1) begin
                    if ($fscanf(fd,"%h",expected)!=1) $fatal(1,"reference");
                    d=lane*pitch+((pitch==1)?32:1);
                    issue(1,d,0,0,expected);
                end
                third=cycles;
                $display("OK %0d %0d %0d %0d %0d",job,part,first-base,second-first,third-second);
            end
        end
        $fclose(fd);
        $finish;
    end
endmodule
