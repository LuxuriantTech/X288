// Four initiators, twelve bank interfaces. One outstanding request per
// initiator and per bank. All lanes are packed low-index first.
module m12_fabric (
    input  wire clk, reset,
    input  wire [3:0] req_valid, req_write,
    output wire [3:0] req_ready,
    input  wire [163:0] req_addr,
    input  wire [255:0] req_wdata,
    output wire [3:0] rsp_valid, rsp_error,
    input  wire [3:0] rsp_ready,
    output wire [255:0] rsp_rdata,

    output wire [11:0] bank_valid, bank_write,
    input  wire [11:0] bank_ready,
    output wire [431:0] bank_addr,
    output wire [767:0] bank_wdata,
    input  wire [11:0] ret_valid, ret_error,
    output wire [11:0] ret_ready,
    input  wire [767:0] ret_rdata
);
    reg [3:0] busy, reject;
    wire [11:0] accepted;
    wire [1:0] route [0:11];
    wire [3:0] eligible, invalid;
    wire [3:0] target [0:3];
    wire [35:0] offset [0:3];
    // Reply selection is latched at acceptance. A client may immediately
    // present its next address even while the previous reply is outstanding.
    reg [3:0] source [0:3];
    genvar i, b;
    generate for (i=0; i<4; i=i+1) begin: ports
        wire legal;
        m12_map map(req_addr[i*41 +: 41], legal, target[i], offset[i]);
        assign invalid[i] = !legal || (|req_addr[i*41 +: 3]);
        assign eligible[i] = !reset && !busy[i] && req_valid[i];
        wire [11:0] take;
        for (b=0; b<12; b=b+1) begin: accepts
            assign take[b] = accepted[b] && route[b] == i;
        end
        assign req_ready[i] = (eligible[i] && invalid[i]) || (|take);
        assign rsp_valid[i] = !reset && busy[i] && (reject[i] || ret_valid[source[i]]);
        assign rsp_error[i] = reject[i] || ret_error[source[i]];
        assign rsp_rdata[i*64 +: 64] = reject[i] ? 0 : ret_rdata[source[i]*64 +: 64];
        always @(posedge clk) begin
            if (reset) begin
                busy[i] <= 0;
                reject[i] <= 0;
                source[i] <= 0;
            end else if (req_ready[i]) begin
                busy[i] <= 1;
                reject[i] <= invalid[i];
                source[i] <= invalid[i] ? 0 : target[i];
            end else if (rsp_valid[i] && rsp_ready[i]) begin
                busy[i] <= 0;
                reject[i] <= 0;
            end
        end
    end endgenerate

    generate for (b=0; b<12; b=b+1) begin: banks
        reg [1:0] head, owner;
        reg pending, locked;
        wire [3:0] ask;
        for (i=0; i<4; i=i+1) begin: select_port
            assign ask[i] = eligible[i] && !invalid[i] && target[i] == b;
        end
        // Search in cyclic order. Lock the selected port if its bank stalls.
        wire [1:0] p1 = head + 2'd1;
        wire [1:0] p2 = head + 2'd2;
        wire [1:0] p3 = head + 2'd3;
        wire [1:0] winner = locked ? owner : ask[head] ? head :
                            ask[p1] ? p1 : ask[p2] ? p2 : p3;
        assign bank_valid[b] = !reset && !pending && ask[winner];
        assign bank_write[b] = req_write[winner];
        assign bank_addr[b*36 +: 36] = offset[winner];
        assign bank_wdata[b*64 +: 64] = req_wdata[winner*64 +: 64];
        assign ret_ready[b] = !reset && pending && rsp_ready[owner];
        assign accepted[b] = bank_valid[b] && bank_ready[b];
        assign route[b] = winner;
        always @(posedge clk) begin
            if (reset) begin
                head <= 0;
                owner <= 0;
                pending <= 0;
                locked <= 0;
            end else if (pending) begin
                if (ret_valid[b] && ret_ready[b]) pending <= 0;
            end else if (bank_valid[b]) begin
                owner <= winner;
                locked <= !bank_ready[b];
                if (bank_ready[b]) begin
                    head <= winner + 2'd1;
                    pending <= 1;
                end
            end
        end
    end endgenerate
endmodule

