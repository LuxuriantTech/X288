// M12 R3 mixed-precision issue, feedback and retirement.
// A command reserves one response slot until its result is consumed.
module m12_core (
    input clk, reset,
    input cmd_valid,
    output cmd_ready,
    input [1:0] cmd_op, cmd_id,
    input [15:0] cmd_a, cmd_b,
    input cmd_parity,
    output rsp_valid,
    input rsp_ready,
    output [1:0] rsp_op, rsp_id,
    output [31:0] rsp_data,
    output [4:0] rsp_flags
);
    localparam LOAD=2'd0, BF16=2'd1, DOT2=2'd2, READ=2'd3;
    reg [31:0] acc [0:3];
    reg [3:0] tag0, tag1, tag2, tag3;
    reg [2:0] busy;
    reg [2:0] outstanding, queued, head, tail;
    reg [40:0] fifo [0:5];

    // Same-context commands wait until the fourth stage can forward.
    wire conflict = (busy[0] && tag0[1:0]==cmd_id) ||
                    (busy[1] && tag1[1:0]==cmd_id) ||
                    (busy[2] && tag2[1:0]==cmd_id);
    assign cmd_ready = !reset && outstanding < 6 && !conflict;
    wire accept = cmd_valid && cmd_ready;
    assign rsp_valid = !reset && queued != 0;
    assign {rsp_op,rsp_id,rsp_data,rsp_flags} = fifo[head];
    wire pop = rsp_valid && rsp_ready;

    wire complete;
    wire [31:0] fp;
    wire [3:0] fp_flags;
    reg [3:0] parity_error;
    reg [31:0] other1, other2, other3;
    wire [4:0] status = parity_error[3] ? 5'b10000 :
                        tag3[3:2]==BF16 ? {1'b0,fp_flags} : 5'b0;
    wire [31:0] value = |status[4:1] ? 32'b0 :
                        tag3[3:2]==BF16 ? fp : other3;
    wire write_acc = complete && tag3[3:2]!=READ && !(|status[4:1]);
    wire [31:0] prior = write_acc && tag3[1:0]==cmd_id ? value : acc[cmd_id];

    // The lane's valid pipeline also times the other operations.
    m12_bf16_mac lane (.clk(clk), .reset(reset), .in_valid(accept),
        .a(cmd_a), .b(cmd_b), .c(prior), .out_valid(complete),
        .result(fp), .flags(fp_flags));

    // Two signed byte products. The final addition wraps modulo 2^32.
    reg signed [15:0] lo, hi;
    reg [31:0] base0;
    wire signed [16:0] dot = $signed({lo[15],lo}) + $signed({hi[15],hi});
    always @(posedge clk) begin
        tag0 <= {cmd_op,cmd_id};
        tag1 <= tag0;
        tag2 <= tag1;
        tag3 <= tag2;
        parity_error <= {parity_error[2:0], ^{cmd_op,cmd_id,cmd_a,cmd_b,cmd_parity}};
        lo <= $signed(cmd_a[7:0]) * $signed(cmd_b[7:0]);
        hi <= $signed(cmd_a[15:8]) * $signed(cmd_b[15:8]);
        base0 <= cmd_op==LOAD ? {cmd_a,cmd_b} : prior;
        other1 <= tag0[3:2]==DOT2 ? base0 + {{15{dot[16]}},dot} : base0;
        other2 <= other1;
        other3 <= other2;
    end

    // Synchronous flush. Data in invalid pipeline/FIFO slots is unspecified.
    integer i;
    always @(posedge clk) begin
        if (reset) begin
            busy <= 0;
            outstanding <= 0;
            queued <= 0;
            head <= 0;
            tail <= 0;
            for (i=0;i<4;i=i+1) acc[i] <= 0;
        end else begin
            busy <= {busy[1:0],accept};
            if (write_acc) acc[tag3[1:0]] <= value;
            if (accept != pop) outstanding <= accept ? outstanding+3'd1 : outstanding-3'd1;
            if (complete != pop) queued <= complete ? queued+3'd1 : queued-3'd1;
            if (complete) begin
                fifo[tail] <= {tag3,value,status};
                tail <= tail==5 ? 0 : tail+3'd1;
            end
            if (pop) head <= head==5 ? 0 : head+3'd1;
        end
    end
endmodule
