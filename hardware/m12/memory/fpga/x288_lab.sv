// Compact FPGA experiment. This wrapper deliberately implements small local
// windows in embedded RAM, not an HBM PHY. Host addresses count 64-bit words.
module x288_lab #(
    parameter integer S=3, C=48
) (
    input wire clk, reset,
    input wire host_valid, host_write,
    input wire [11:0] host_index,
    input wire [63:0] host_data,
    output wire host_ready,
    output reg reply_valid, reply_error,
    output wire [63:0] reply_data
);
    reg [3:0] active;
    reg [7:0] status_reg;
    reg [7:0] op;
    reg [163:0] a,b,d;
    reg [63:0] beats,scale;
    wire [3:0] done,accept;
    wire [7:0] status;
    wire [4:0] stack;
    wire [35:0] offset;
    wire req,wr;
    wire [63:0] payload;
    reg response,bad;
    reg [63:0] ram [0:2047];
    reg [63:0] q;
    reg [63:0] control_read;
    reg mem_read;
    wire is_mem=host_index[11];
    wire start=host_index==12'h020;
    wire result=host_index==12'h021;
    wire config_word=(host_index<16);
    wire [1:0] number=host_index[3:2];
    wire local_window=host_index[10:6]<4*S;
    wire in_window=(offset[35:9]==0 && offset[2:0]==0 && stack<4*S);
    wire [10:0] ram_addr=req ? {stack,offset[8:3]} : host_index[10:0];
    assign host_ready=!reset && active==0 && (&accept);
    wire take=host_ready && host_valid;
    wire launch=take && host_write && start && (|host_data[3:0]) && !(|host_data[63:4]);
    wire store=(req && wr && in_window) || (take && host_write && is_mem && local_window);
    assign reply_data=(!reply_valid || reply_error) ? 64'd0 : mem_read ? q : control_read;
    // Both clients use a single registered port. Launch blocks all host traffic
    // through the last completion. Warm reset preserves committed RAM writes.
    always @(posedge clk) begin
        if (!reset && store) ram[ram_addr]<=req ? payload : host_data;
        q<=ram[ram_addr];
    end
    x288_cluster #(.S(S), .C(C)) cluster (
        .clk(clk), .reset(reset), .cmd_valid(launch ? host_data[3:0] : 4'd0), .cmd_ready(accept),
        .cmd_op(op), .cmd_a(a), .cmd_b(b), .cmd_dst(d), .cmd_beats(beats), .cmd_scale(scale),
        .done_valid(done), .done_ready(4'hf), .status(status),
        .req_valid(req), .req_ready(1'b1), .req_write(wr), .req_addr(),
        .req_stack(stack), .req_local(offset), .req_wdata(payload), .req_core(),
        .rsp_valid(response), .rsp_ready(), .rsp_error(bad), .rsp_rdata(q)
    );
    integer k;
    always @(posedge clk) begin
        if(reset) begin
            a<=0; b<=0; d<=0; op<=0; beats<=0; scale<=0;
            active<=0; status_reg<=0; response<=0; bad<=0;
            reply_valid<=0; reply_error<=0; mem_read<=0; control_read<=0;
        end else begin
            response<=req; bad<=req && !in_window;
            active<=launch ? host_data[3:0] : active & ~done;
            if(launch) status_reg<=0;
            for(k=0;k<4;k=k+1)
                if(done[k]) status_reg[2*k+:2]<=status[2*k+:2];
            reply_valid<=take;
            reply_error<=0; control_read<=0;
            mem_read<=take && !host_write && is_mem;
            if(take) begin
                if(is_mem) reply_error<=!local_window;
                else if(config_word && host_write) begin
                    if(host_index[1:0]!=3 && (|host_data[63:41])) reply_error<=1;
                    else case(host_index[1:0])
                       0:a[41*number+:41]<=host_data[40:0];
                       1:b[41*number+:41]<=host_data[40:0];
                       2:d[41*number+:41]<=host_data[40:0];
                       3:if(|host_data[63:34]) reply_error<=1; else begin
                           op[2*number+:2]<=host_data[1:0];
                           beats[16*number+:16]<=host_data[17:2];
                           scale[16*number+:16]<=host_data[33:18];
                         end
                    endcase
                end else if(result && !host_write) control_read<={56'b0,status_reg};
                else if(!launch) reply_error<=1;
            end
        end
    end
endmodule
