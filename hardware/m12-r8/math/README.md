# X288 M12 R8 row arithmetic

`m12_math.sv` contains one standalone SystemVerilog module, including the exponential lookup table. It accepts a single row at a time. Lane zero occupies the least significant bits. Each transfer occurs on a rising clock edge when both valid and ready are high. An active-high synchronous reset discards the pending operation and masks both handshake outputs. Data is meaningful only while its valid signal is high.

| is_soft | Input row | Output row | Clocks to valid | Earliest transfer | Minimum issue interval |
|---|---|---|---:|---:|---:|
| 0 | 32 signed bytes | 32 normalized signed bytes | 70 | 71 | 72 |
| 1 | 8 signed 16-bit scores in bits 127:0 | 8 probability bytes in bits 63:0, zero above | 48 | 49 | 50 |

The accepting edge is edge 0. Output valid rises just after the indicated edge. A stalled result remains stable and holds off the next input. In softmax mode the three-bit query selects the final visible key, inclusive. The other keys contribute neither to the peak nor to the sum. RMSNorm ignores query.

## RMSNorm

For each signed byte, let `a` denote its magnitude, including 128 for the most negative byte. The denominator is `d = 32 + sum(a*a)` over all 32 lanes. R7 rounds `a * sqrt(32768/d)` to nearest, with ties away from zero. The hardware clips the magnitude to 127 and restores the sign.

Two multipliers accumulate the squares in 16 pairs plus one pipeline flush. A shared 35-step root calculation and one ceiling step produce the integer gain `G = ceil(sqrt(2^73 / d))`. The two multipliers then scale 16 pairs plus one pipeline flush. Bit 28 of each product rounds the 29-bit fractional part.

The root recurrence starts at `q=0, p=0, r=8`. After j steps, `q = floor(sqrt(8 * 4^j / d))`, `p = d*q` and `r = 8 * 4^j - d*q*q`. Appending one is possible if `4*r >= 4*p + d`. The trial subtracts that cost, otherwise the new remainder is simply four times the old one. A nonzero final remainder increments q. With `32 <= d <= 524320`, the maximum prefix fits 35 bits, p fits 47 bits, and `r < 2*p + d` fits 49 bits. Each scaled magnitude before rounding is at most `sqrt(32768) + 128/2^29 < 182`.

The upward gain error must never promote a value below a half-integer. For every magnitude 1 through 128 and every rounding boundary `k + 1/2` for k from 0 through 126, the exact comparison changes after

```
d0 = floor(2^17 * a^2 / (2*k + 1)^2).
```

Both the exact and quantized comparisons decrease monotonically with d. The audit checks d0 and d0+1, clipped to the possible interval from `32+a^2` to `32+a^2+31*128^2`. These 32,512 endpoint checks cover the precision choice for every input magnitude and denominator. Zero always maps to zero. This argument concerns arithmetic precision. RTL behavior is tested on the finite cases below.

## Causal softmax

The first eight cycles scan the visible peak. The next eight replace scores with Q15 masses and accumulate an 18-bit total. Unsigned subtraction represents any visible peak gap up to 65535. Gaps of 178 or more map to zero. The visible peak supplies a mass of 32767, so the divisor is always positive. The total is at most 262136. Four groups each take one load and seven restoring-division steps for two lanes. The quotient is `floor((127 * mass + floor(total / 2)) / total)`. Independent rounding can make the sum of the result bytes differ from 127.

## Reproduction

Run from the R8 directory with Python 3.9 or newer. The first command uses only the standard library. The second additionally requires Icarus Verilog and vvp on PATH. The recorded simulation used Icarus 13.0.

```sh
python math/audit.py
python math/audit.py --rtl
```

The first command regenerates the reference stream, checks the table and precision boundaries, and compares counts and SHA-256 digests with `results.json`. Source digests normalize CRLF to LF. The second compiles the module and `tb.sv` in a temporary directory, then checks every output bit, fixed latency, input exclusion, stalled data and reset recovery. It holds the following request pending while a row is busy.

The 2,715 accepted rows include all 288 arithmetic rows from the three R7 seeds and the suffix, saturation and zero variants of seed 288. Additional inputs cover constant and isolated signed bytes, exact half steps and close boundaries, all query positions, signed score extrema, lookup gaps and deterministic pseudorandom rows. The bench checks 1,521 RMSNorm and 1,074 softmax completions with 10,377 stalled-output cycles. It cancels 120 other rows, exercising reset at every offset from acceptance through the pending result for both operations. These are digital simulation results. They establish no clock frequency or physical timing margin.
