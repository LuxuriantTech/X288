// 256-byte stack striping inside 2 MiB quadrant stripes. Byte addresses.
module x288_hbm_map #(
    parameter integer S = 3,
    parameter integer C = 48
) (
    input  wire [40:0] addr,
    output wire        legal,
    output wire [1:0]  quadrant,
    output wire [4:0]  stack,
    output wire [35:0] local_byte
);
    localparam [40:0] LIMIT = (41'd4 * S * C) << 30;
    wire [30:0] seq = {addr[40:23], addr[20:8]};
    wire [30:0] row = seq / S;
    wire [2:0] slot = seq % S;
    assign legal = addr < LIMIT;
    assign quadrant = addr[22:21];
    assign stack = quadrant * S + slot;
    assign local_byte = {row[27:0], addr[7:0]};
endmodule
