// M12 decimal capacity. This is a byte mapper. Alignment belongs to the fabric.
module m12_map (
    input  wire [40:0] addr,
    output wire        legal,
    output wire [3:0]  bank,
    output wire [35:0] local_byte
);
    assign legal = addr < 41'd576000000000;
    // The last group fits four shortened stripes, each a multiple of 256.
    wire tail = addr >= 41'd575995379712;
    wire [22:0] pos = addr[22:0];
    wire [1:0] q = !tail ? addr[22:21] :
                   pos < 1155072 ? 0 : pos < 2310144 ? 1 :
                   pos < 3465216 ? 2 : 3;
    wire [22:0] base = q == 0 ? 0 : q == 1 ? 1155072 :
                       q == 2 ? 2310144 : 3465216;
    wire [22:0] part = pos - base;
    wire [29:0] line = {addr[39:23], (tail ? part[20:8] : addr[20:8])};

    // Exact floor(line / 3) for unsigned line < 2^30. Rounding the reciprocal
    // up adds < 1/6 to the quotient. The largest original fraction is 2/3.
    wire [60:0] product = line * 31'd1431655766;
    wire [28:0] row = product[60:32];
    wire [1:0] slot = line[1:0] - (row[1:0] + {row[0],1'b0});
    assign bank = q * 3 + slot;
    assign local_byte = {row[27:0], addr[7:0]};
endmodule
