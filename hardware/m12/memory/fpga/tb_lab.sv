// Host-level tests. No hierarchical reads of the design or assumptions about memory contents.
module tb_lab #(parameter integer S=3,C=48);
    reg clk=0, reset=1, valid=0, wr=0;
    reg [11:0] idx=0;
    reg [63:0] data=0;
    wire ready, seen, err;
    wire [63:0] value;
    integer checks=0, delays=0, i, j;
    always #5 clk=~clk;
    initial begin #200000; $fatal(1,"timeout"); end
    x288_lab #(.S(S), .C(C)) dut(
        .clk(clk), .reset(reset), .host_valid(valid), .host_write(wr),
        .host_index(idx), .host_data(data), .host_ready(ready),
        .reply_valid(seen), .reply_error(err), .reply_data(value)
    );

    task automatic transfer(input bit write_en,input [11:0] address, input [63:0] payload,input bit expect_error);
        begin
            @(negedge clk); valid=1;wr=write_en;idx=address;data=write_en?payload:0;
            while(!ready) begin
                @(negedge clk);delays=delays+1;
            end
            @(posedge clk); #1;
            if(seen!==1 || err!==expect_error || (!write_en && value!==payload))
                $fatal(1,"wrong host response %h %h %h %b %b",address,payload,value,seen,err);
            checks=checks+1;
            valid=0;
        end
    endtask
    task automatic put(input [11:0] address,input [63:0] payload);
        transfer(1,address,payload,0);
    endtask
    task automatic check(input [11:0] address,input [63:0] expected);
        transfer(0,address,expected,0);
    endtask
    function automatic [11:0] loc(input integer core, input integer slot, input integer wordno);
        loc=2048+(core*S+slot)*64+wordno;
    endfunction
    task automatic config_core(input integer core, input [40:0] dest,input integer op);
        reg [40:0] base;
        begin
            base=core*2097152;
            put(core*4,base); put(core*4+1,base+256);
            put(core*4+2,base+dest);put(core*4+3,(1<<18)+(2<<2)+op);
        end
    endtask
    initial begin
        repeat(3) @(negedge clk);reset=0;
        // Touched storage covers both ends of all mapped stack windows.
        for(i=0;i<4*S;i=i+1) begin
            put(2048+64*i,i+100); put(2048+64*i+63,999-i);
        end
        for(i=0;i<4*S;i=i+1) begin
            check(2048+64*i,i+100);check(2048+64*i+63,999-i);
        end
        transfer(0,2048+4*S*64,0,1);
        transfer(1,32,0,1);transfer(1,32,16,1);
        transfer(1,0,64'd1<<41,1);
        transfer(1,3,64'd1<<34,1);
        transfer(0,0,0,1);transfer(1,33,1,1);
        for(i=0;i<4;i=i+1) begin
            for(j=0;j<2;j=j+1)begin
                put(loc(i,0,j),64'h0004_0003_0002_0001+i);
                put(loc(i,1,j),64'h0001_0001_0001_0001);
            end
            config_core(i,512,0);
        end
        put(32,15);check(33,0);
        for(i=0;i<4;i=i+1) check(loc(i,2,0),20+2*i);
        for(i=0;i<4;i=i+1) config_core(i,0,1);
        put(32,15);check(33,0);
        for(i=0;i<4;i=i+1)begin
            for(j=0;j<2;j=j+1) check(loc(i,0,j),64'h0003_0002_0001_0000+i);
            config_core(i,512,0);
        end
        put(32,15);check(33,0);
        for(i=0;i<4;i=i+1)check(loc(i,2,0),12+2*i);
        // A physically legal address outside the small lab RAM must fault,
        // never wrap into the low window. Reject a misaligned second core.
        put(2,2*S*256);put(4,1);put(32,3);check(33,6);
        check(loc(0,0,0),64'h0003_0002_0001_0000);
        config_core(0,512,0);put(32,1);check(33,0);
        @(negedge clk);reset=1;repeat(2) @(negedge clk);reset=0;
        check(33,0);check(loc(0,2,0),12);
        // Descriptor reset leaves zero beats, which is invalid.
        put(32,1);check(33,1);
        if(delays<1)$fatal(1,"host was never backpressured");
        $display("PASS stacks=%0d checks=%0d wait_cycles=%0d",4*S,checks,delays);$finish;
    end
endmodule
