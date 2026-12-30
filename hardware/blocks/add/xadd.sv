`timescale 1ns/1ps
`default_nettype none

// Combinational binary32 addition. Round to nearest, ties to even.
// Gradual underflow, signed zero, infinities and one canonical quiet NaN.
module xadd (
    input wire [31:0] a,
    input wire [31:0] b,
    output wire [31:0] y
);
    function automatic [31:0] add_rne(input [31:0] u, input [31:0] v);
        reg [31:0] hi, lo;
        reg [7:0] exp, elo, gap;
        reg [4:0] shift;
        reg [26:0] big_m, small_m, aligned, norm;
        reg [53:0] split;
        reg [27:0] total;
        reg [24:0] rounded;
        reg inc;
        integer step;
        begin
            // Magnitude order also orders the effective exponents.
            hi = (u[30:0] >= v[30:0]) ? u : v;
            lo = (u[30:0] >= v[30:0]) ? v : u;
            exp = (hi[30:23] == 0) ? 8'd1 : hi[30:23];
            elo = (lo[30:23] == 0) ? 8'd1 : lo[30:23];
            big_m = {|hi[30:23], hi[22:0], 3'b000};
            small_m = {|lo[30:23], lo[22:0], 3'b000};

            // Alignment keeps guard and round plus a jammed low bit.
            gap = exp - elo;
            shift = (gap >= 27) ? 5'd27 : gap[4:0];
            split = {small_m, 27'b0} >> shift;
            aligned = {split[53:28], |split[27:0]};
            total = (hi[31] == lo[31]) ? ({1'b0,big_m} + {1'b0,aligned})
                                       : ({1'b0,big_m} - {1'b0,aligned});

            // A carry shifts right once. On cancellation, normalize left
            // only as far as the smallest effective exponent permits.
            norm = total[26:0];
            if (total[27]) begin
                norm = {total[27:2], |total[1:0]};
                exp = exp + 8'd1;
            end else begin
                for (step = 16; step > 0; step = step >> 1) begin
                    if ((norm >> (27-step)) == 0 && exp > step) begin
                        norm = norm << step;
                        exp = exp - step;
                    end
                end
            end

            inc = norm[2] && (norm[3] || norm[1] || norm[0]);
            rounded = {1'b0, norm[26:3]} + inc;
            if (rounded[24]) exp = exp + 8'd1;
            if (!rounded[24] && !rounded[23]) exp = 0;

            if (hi[30:23] == 8'hff) begin
                if (hi[22:0] != 0 || (lo[30:23] == 8'hff && hi[31] != lo[31]))
                    add_rne = 32'h7fc00000;
                else add_rne = hi;
            end else if (total == 0)
                add_rne = {hi[31] & lo[31], 31'b0};
            else if (exp == 8'hff)
                add_rne = {hi[31], 8'hff, 23'b0};
            else
                add_rne = {hi[31], exp, rounded[22:0]};
        end
    endfunction

    assign y = add_rne(a, b);
endmodule

`default_nettype wire
