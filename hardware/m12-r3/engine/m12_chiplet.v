// One signed 8x8 MAC. A 64-bit input beat holds four adjacent (x,y) pairs.
module m12_int8_engine (
    input clk, reset, start,
    input [4:0] beats,
    output ask, store,
    output [4:0] word,
    output [31:0] result,
    input grant, reply, fault,
    input [63:0] data,
    output reg finished, failed
);
    localparam IDLE=0, REQUEST=1, WAIT_DATA=2, MAC=3, WRITE=4, WAIT_ACK=5, FLUSH=6;
    reg [2:0] state;
    reg [4:0] index;
    reg [1:0] lane;
    reg [63:0] pairs;
    reg signed [31:0] acc;
    wire signed [7:0] x = pairs[7:0];
    wire signed [7:0] y = pairs[15:8];
    wire signed [15:0] xy = x*y;
    reg signed [15:0] product;
    assign ask = state == REQUEST || state == WRITE;
    assign store = state == WRITE;
    assign word = store ? 5'd31 : index;
    assign result = acc;

    always @(posedge clk) begin
        if (reset || start) begin
            state <= reset ? IDLE : REQUEST;
            index <= 0;
            lane <= 0;
            acc <= 0;
            pairs <= 0;
            finished <= 0;
            failed <= 0;
        end else if (reply && fault) begin
            state <= IDLE;
            failed <= 1;
            finished <= 1;
        end else case (state)
            REQUEST: if (grant) state <= WAIT_DATA;
            WAIT_DATA: if (reply) begin
                pairs <= data;
                lane <= 0;
                state <= MAC;
            end
            MAC: begin
                product <= xy;
                if (lane != 0) acc <= acc + product;
                pairs <= pairs >> 16;
                lane <= lane + 1'b1;
                if (lane == 3) state <= FLUSH;
            end
            FLUSH: begin
                acc <= acc + product;
                index <= index + 1'b1;
                state <= index + 1'b1 == beats ? WRITE : REQUEST;
            end
            WRITE: if (grant) state <= WAIT_ACK;
            WAIT_ACK: if (reply) begin
                state <= IDLE;
                finished <= 1;
            end
            default: state <= IDLE;
        endcase
    end
endmodule

// One fixed stripe of cores. Grant reserves a core in the pipeline. Only
// req_valid && req_ready creates an external obligation. A reserved core
// keeps its index and accumulator unchanged until its reply is delivered.
module m12_group #(
    parameter N=22
) (
    input clk, reset, start,
    input [N-1:0] candidates, stores,
    input [5*N-1:0] words,
    input [32*N-1:0] results,
    input [27:0] base_row,
    output [N-1:0] grant,
    output reg [N-1:0] reply,
    output reg fault,
    output reg [63:0] data,
    output req_valid, req_write, req_parity,
    input req_ready,
    output [35:0] req_addr,
    output [63:0] req_wdata,
    input rsp_valid, rsp_error, rsp_parity,
    output rsp_ready,
    input [63:0] rsp_rdata
);
    reg [N-1:0] mask, pick, queued, owner;
    reg picking, buffered, offering, pending;
    reg pick_write, buf_write, out_write, out_parity, address_parity;
    reg [32:0] buf_addr, out_addr;
    reg [31:0] buf_data, out_data;
    wire [N-1:0] suffix = candidates & mask;
    wire [N-1:0] pool = |suffix ? suffix : candidates;
    wire [N-1:0] after_first;
    assign after_first[0] = 0;
    genvar k;
    generate for (k=1; k<N; k=k+1) begin: prefix
        assign after_first[k] = |pool[k-1:0];
    end endgenerate
    wire [N-1:0] winner = pool & ~after_first;
    // Allow a new offer to become visible just after a reply is accepted.
    wire advance = !offering && (!pending || rsp_valid);
    wire load = !buffered || advance;
    wire select_next = !picking || load;
    assign grant = winner & {N{select_next}};
    assign req_valid = !reset && offering;
    assign req_write = out_write;
    assign req_parity = out_parity;
    assign req_addr = {out_addr,3'b000};
    assign req_wdata = {{32{out_data[31]}},out_data};
    assign rsp_ready = !reset && pending;

    integer i;
    reg [4:0] word, slot;
    reg [31:0] selected;
    always @* begin
        word = 0;
        slot = 0;
        selected = 0;
        for (i=0; i<N; i=i+1) begin
            word = word | (words[i*5 +: 5] & {5{pick[i]}});
            slot = slot | (i[4:0] & {5{pick[i]}});
            selected = selected | (results[i*32 +: 32] & {32{pick[i]}});
        end
    end

    always @(posedge clk) begin
        if (reset || start) begin
            mask <= {N{1'b1}};
            picking <= 0;
            buffered <= 0;
            offering <= 0;
            pending <= 0;
            reply <= 0;
        end else begin
            if (select_next) begin
                picking <= |pool;
                pick <= winner;
                pick_write <= |(winner & stores);
                if (|pool) mask <= after_first;
            end
            if (load) begin
                buffered <= picking;
                queued <= pick;
                buf_write <= pick_write;
                buf_addr <= {base_row + {23'd0,slot}, pick_write ? 5'd31 : word};
                buf_data <= pick_write ? selected : 32'd0;
            end
            if (advance) begin
                offering <= buffered;
                owner <= queued;
                out_write <= buf_write;
                out_addr <= buf_addr;
                out_data <= buf_data;
                address_parity <= ^{buf_write,buf_addr};
                // The 32 extra copies of the sign bit cancel in XOR.
                out_parity <= ^{buf_write,buf_addr,buf_data};
            end else if (offering && req_ready) begin
                offering <= 0;
                pending <= 1;
            end
            reply <= 0;
            if (pending && rsp_valid) begin
                pending <= 0;
                reply <= owner;
                fault <= rsp_error || (rsp_parity != ^{address_parity,rsp_error,rsp_rdata});
                data <= rsp_rdata;
            end
        end
    end
endmodule

module m12_chiplet (
    input clk, reset, drain,
    output drained,
    input cmd_valid,
    output cmd_ready,
    input [37:0] cmd_base,
    input [4:0] cmd_beats,
    output reg done_valid,
    input done_ready,
    output reg [1:0] status,
    output reg [63:0] failed,
    output [2:0] req_valid, req_write, req_parity,
    input [2:0] req_ready,
    output [107:0] req_addr,
    output [191:0] req_wdata,
    input [2:0] rsp_valid, rsp_error, rsp_parity,
    output [2:0] rsp_ready,
    input [191:0] rsp_rdata
);
    reg running;
    reg [4:0] beats;
    reg [27:0] base_row;
    reg [1:0] first;
    assign cmd_ready = !reset && !drain && !running && !done_valid;
    assign drained = !reset && drain && !running && !done_valid;
    wire invalid = (|cmd_base[7:0]) || !cmd_beats || cmd_base > 38'd143999983616;
    // Long division in base 64. Each digit dividend is at most 191.
    // floor(d*171/512) = floor(d/3) throughout this range.
    reg [2:0] setup;
    reg [29:0] digits;
    wire [7:0] dividend = {first,digits[29:24]};
    wire [15:0] scaled = dividend * 8'd171;
    wire [5:0] digit = scaled[14:9];
    wire [1:0] residual = dividend[1:0] - (digit[1:0] + {digit[0],1'b0});
    wire start = setup == 1;
    wire [63:0] finished, errors;
    wire [2:0] v, w, p, ready;
    wire [107:0] a;
    wire [191:0] d;

    genvar b, i;
    generate for (b=0; b<3; b=b+1) begin: groups
        localparam N = b==0 ? 22 : 21;
        // Core 3*i+b always belongs to stripe b. Rotate only the three
        // physical ports. A stripe crossing group 2 starts one row later.
        wire [2:0] sum = {1'b0,first} + b;
        wire [1:0] bank = sum >= 3 ? sum - 3 : sum;
        wire [27:0] origin = base_row + (sum >= 3);
        wire [N-1:0] ask, store, grant, reply;
        wire [N*5-1:0] words;
        wire [N*32-1:0] results;
        wire [63:0] data;
        wire fault;
        for (i=0; i<N; i=i+1) begin: cores
            m12_int8_engine core (
                .clk(clk), .reset(reset), .start(start), .beats(beats),
                .ask(ask[i]), .store(store[i]), .word(words[i*5 +: 5]),
                .result(results[i*32 +: 32]), .grant(grant[i]), .reply(reply[i]),
                .fault(fault), .data(data), .finished(finished[3*i+b]), .failed(errors[3*i+b])
            );
        end
        m12_group #(.N(N)) arb (
            .clk(clk), .reset(reset), .start(start),
            .candidates(ask), .stores(store), .words(words), .results(results),
            .base_row(origin), .grant(grant), .reply(reply), .fault(fault), .data(data),
            .req_valid(v[b]), .req_write(w[b]), .req_parity(p[b]),
            .req_ready(req_ready[bank]), .req_addr(a[b*36 +: 36]),
            .req_wdata(d[b*64 +: 64]), .rsp_valid(rsp_valid[bank]),
            .rsp_error(rsp_error[bank]), .rsp_parity(rsp_parity[bank]),
            .rsp_ready(ready[b]), .rsp_rdata(rsp_rdata[bank*64 +: 64])
        );
        wire [1:0] stripe = first==0 ? b : first==1 ? (b+2)%3 : (b+1)%3;
        assign req_valid[b] = v[stripe];
        assign req_write[b] = w[stripe];
        assign req_parity[b] = p[stripe];
        assign req_addr[b*36 +: 36] = a[stripe*36 +: 36];
        assign req_wdata[b*64 +: 64] = d[stripe*64 +: 64];
        assign rsp_ready[b] = ready[stripe];
    end endgenerate

    always @(posedge clk) begin
        if (reset) begin
            running <= 0;
            beats <= 0;
            base_row <= 0;
            first <= 0;
            setup <= 0;
            done_valid <= 0;
            failed <= 0;
            status <= 0;
        end else if (cmd_ready && cmd_valid) begin
            running <= !invalid;
            done_valid <= invalid;
            status <= invalid ? 1 : 0;
            failed <= 0;
            beats <= cmd_beats;
            digits <= cmd_base[37:8];
            base_row <= 0;
            first <= 0;
            setup <= invalid ? 0 : 6;
        end else if (setup != 0) begin
            setup <= setup - 1'b1;
            if (!start) begin
                digits <= {digits[23:0],6'd0};
                base_row <= {base_row[21:0],digit};
                first <= residual;
            end
        end else if (running && (&finished)) begin
            running <= 0;
            done_valid <= 1;
            failed <= errors;
            status <= |errors ? 2 : 0;
        end else if (done_valid && done_ready) done_valid <= 0;
    end
endmodule
