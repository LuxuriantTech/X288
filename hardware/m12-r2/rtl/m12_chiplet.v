// One signed 8x8 MAC. A 64-bit input beat holds four adjacent (x,y) pairs.
module m12_core (
    input clk, reset, start,
    input [4:0] beats,
    output ask, store,
    output [4:0] word,
    output [31:0] result,
    input grant, reply, fault,
    input [63:0] data,
    output reg finished, failed
);
    localparam IDLE=0, REQUEST=1, WAIT_DATA=2, MAC=3, WRITE=4, WAIT_ACK=5;
    reg [2:0] state;
    reg [4:0] index;
    reg [1:0] lane;
    reg [63:0] pairs;
    reg signed [31:0] acc;
    wire signed [7:0] x = pairs[7:0];
    wire signed [7:0] y = pairs[15:8];
    wire signed [15:0] xy = x*y;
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
                acc <= acc + xy;
                pairs <= pairs >> 16;
                lane <= lane + 1'b1;
                if (lane == 3) begin
                    index <= index + 1'b1;
                    state <= index + 1'b1 == beats ? WRITE : REQUEST;
                end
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

// One local stack group. The one-hot mask selects the cyclic suffix after the
// last accepted requester. When no eligible bit remains, wrap to the beginning.
module m12_group (
    input clk, reset, start,
    input [63:0] candidates, stores,
    input [319:0] words,
    input [2047:0] results,
    input [27:0] base_row,
    input [1:0] first,
    output [63:0] grant, reply,
    output fault,
    output req_valid, req_write, req_parity,
    input req_ready,
    output [35:0] req_addr,
    output [63:0] req_wdata,
    input rsp_valid, rsp_error, rsp_parity,
    output rsp_ready,
    input [63:0] rsp_rdata
);
    reg [63:0] mask, owner;
    reg locked, pending, address_parity;
    wire [63:0] suffix = candidates & mask;
    wire [63:0] pool = |suffix ? suffix : candidates;
    wire [63:0] winner = locked ? owner : pool & (~pool + 64'd1);
    assign req_valid = !reset && !pending && |winner;
    assign req_write = |(winner & stores);
    assign grant = winner & {64{req_valid && req_ready}};
    assign rsp_ready = !reset && pending;
    assign reply = owner & {64{rsp_valid && rsp_ready}};
    assign fault = rsp_error || (rsp_parity != ^{address_parity,rsp_error,rsp_rdata});

    integer i;
    reg [4:0] selected_word;
    reg [31:0] selected_data;
    reg [4:0] row_delta;
    // The local line for record i is floor((first+i)/3) beyond base_row.
    // All quotients and remainders of i are constants after elaboration.
    always @* begin
        selected_word = 0;
        selected_data = 0;
        row_delta = 0;
        for (i=0; i<64; i=i+1) begin
            selected_word = selected_word | (words[i*5 +: 5] & {5{winner[i]}});
            selected_data = selected_data | (results[i*32 +: 32] & {32{winner[i]}});
            row_delta = row_delta | (((i/3) + ((i%3 + first) >= 3)) & {5{winner[i]}});
        end
    end
    wire [27:0] row = base_row + row_delta;
    assign req_addr = {row,selected_word,3'b000};
    assign req_wdata = req_write ? {{32{selected_data[31]}},selected_data} : 64'd0;
    assign req_parity = ^{req_write, req_addr, req_wdata};

    always @(posedge clk) begin
        if (reset || start) begin
            mask <= ~64'd0;
            owner <= 0;
            locked <= 0;
            pending <= 0;
            address_parity <= 0;
        end else if (pending) begin
            if (rsp_valid) pending <= 0;
        end else if (req_valid) begin
            owner <= winner;
            locked <= !req_ready;
            if (req_ready) begin
                mask <= ~(winner | (winner - 64'd1));
                pending <= 1;
                address_parity <= ^{req_write,req_addr};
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
    wire start = cmd_valid && cmd_ready && !invalid;
    wire [29:0] line = cmd_base[37:8];
    // floor(line/3) for a 30-bit unsigned dividend.
    wire [60:0] scaled = line * 31'd1431655766;
    wire [27:0] quotient = scaled[59:32];
    wire [1:0] remainder = line[1:0] - (quotient[1:0] + {quotient[0],1'b0});

    wire [63:0] ask, store, finished, errors;
    wire [319:0] words;
    wire [2047:0] results;
    wire [191:0] members, grants, replies;
    wire [2:0] faults;
    genvar i, b;
    generate for (i=0; i<64; i=i+1) begin: cores
        wire [2:0] local_id = first + (i%3);
        wire [1:0] group_id = local_id >= 3 ? local_id - 3 : local_id;
        for (b=0; b<3; b=b+1) begin: homes
            assign members[b*64+i] = group_id == b;
        end
        wire grant = grants[i] | grants[i+64] | grants[i+128];
        wire reply = replies[i] | replies[i+64] | replies[i+128];
        m12_core core (
            .clk(clk), .reset(reset), .start(start), .beats(beats),
            .ask(ask[i]), .store(store[i]), .word(words[i*5 +: 5]),
            .result(results[i*32 +: 32]), .grant(grant), .reply(reply),
            .fault(faults[group_id]), .data(rsp_rdata[group_id*64 +: 64]),
            .finished(finished[i]), .failed(errors[i])
        );
    end endgenerate
    generate for (b=0; b<3; b=b+1) begin: groups
        m12_group arb (
            .clk(clk), .reset(reset), .start(start),
            .candidates(ask & members[b*64 +: 64]), .stores(store),
            .words(words), .results(results), .base_row(base_row), .first(first),
            .grant(grants[b*64 +: 64]), .reply(replies[b*64 +: 64]), .fault(faults[b]),
            .req_valid(req_valid[b]), .req_write(req_write[b]), .req_parity(req_parity[b]),
            .req_ready(req_ready[b]), .req_addr(req_addr[b*36 +: 36]),
            .req_wdata(req_wdata[b*64 +: 64]), .rsp_valid(rsp_valid[b]),
            .rsp_error(rsp_error[b]), .rsp_parity(rsp_parity[b]),
            .rsp_ready(rsp_ready[b]), .rsp_rdata(rsp_rdata[b*64 +: 64])
        );
    end endgenerate
    always @(posedge clk) begin
        if (reset) begin
            running <= 0;
            beats <= 0;
            base_row <= 0;
            first <= 0;
            done_valid <= 0;
            failed <= 0;
            status <= 0;
        end else if (cmd_ready && cmd_valid) begin
            running <= !invalid;
            done_valid <= invalid;
            status <= invalid ? 1 : 0;
            failed <= 0;
            beats <= cmd_beats;
            base_row <= quotient;
            first <= remainder;
        end else if (running && (&finished)) begin
            running <= 0;
            done_valid <= 1;
            failed <= errors;
            status <= |errors ? 2 : 0;
        end else if (done_valid && done_ready) done_valid <= 0;
    end
endmodule
