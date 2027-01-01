# X288 M12 R2 | BF16 multiply and FP32 accumulation lane

[m12_bf16_mac.v](m12_bf16_mac.v) implements one independent, pipelined arithmetic lane. The expression is `roundToFP32(a * b + c)` with BF16 multiplicands, an FP32 addend and one final round to nearest, ties to even. This lane is a separate synthesis target. The adjacent 64-core INT8 chiplet does not instantiate it.

## Interface and pipeline

The single Verilog-2005 module is `m12_bf16_mac`. Inputs are `clk`, synchronous active-high `reset`, `in_valid`, BF16 bit patterns `a[15:0]` and `b[15:0]`, and the FP32 bit pattern `c[31:0]`. Outputs are `out_valid`, `result[31:0]` and `flags[3:0]`.

There are four registered stages. An input sampled on rising edge N produces a valid output immediately after edge N+3. Independent operations may enter on consecutive edges. Invalid slots propagate as bubbles. Reset discards in-flight valid slots. The output payload has meaning only when valid. There is no ready signal, internal accumulator register or bypass around a dependent operation. A caller must supply the addend and manage feedback dependencies. With a direct external feedback connection, a result can next be sampled as an addend at edge N+4.

1. Decode signs and exponents, multiply the two 8-bit significands exactly, and normalize the product.
2. Compare magnitudes and align the smaller value. Preserve guard, round and sticky bits. An exponent gap of 27 or more reduces the smaller nonzero operand to a sticky bit.
3. Add or subtract magnitudes. Cancellation by many leading bits requires a gap of at most one, where alignment has lost no bits.
4. Normalize using a leading-zero shift tree. Round once, renormalize a rounding carry and check the exponent range.

The datapath retains the product exponent beyond the FP32 range until after addition. For example, a product above the largest FP32 number can cancel with a negative addend to produce a finite normal answer. Large discarded exponent gaps still affect inexact status.

## Numerical contract

Inputs may be finite normal values or signed zeros. BF16 uses one sign bit, eight exponent bits and seven fraction bits. FP32 uses 23 fraction bits. Both formats use exponent bias 127. Results are normal FP32 values or canonical positive zero. The design has a deliberately bounded domain and does not implement full IEEE 754 exception semantics.

| Flags | Output and meaning |
| --- | --- |
| 0000 | Exact finite normal result or exact zero, including exact cancellation |
| 0001 | Inexact normal result rounded to nearest, ties to even |
| 0011 | Nonzero exact magnitude below 2^-126 before rounding, flushed to positive zero |
| 0101 | Rounded exponent above 127, positive zero sentinel |
| 1000 | At least one NaN, infinity or nonzero subnormal input, positive zero sentinel |

An unsupported input takes priority. The underflow rule applies even when an exact tiny answer could otherwise round up to the minimum normal. A consumer must inspect flags before using a sentinel. There is no NaN payload propagation, gradual underflow, selectable rounding mode or compliant signed-zero propagation.

## Replay

Run the following commands inside this directory. Python 3.10 or later is recommended.

```sh
python -B -S audit.py
python -B verify.py
python -B verify.py --synth --output rerun.json
```

The first command checks source hashes with normalized line endings, regenerates reference data and validates the consistency of [results.json](results.json) using the Python standard library. The second runs Icarus Verilog and vvp, including three negative controls on temporary RTL copies. The third adds generic Yosys or YoWASP Yosys synthesis. Add `--work scratch` to retain generated traces and logs in a dedicated directory.

[bf16_oracle.py](bf16_oracle.py) represents the full expression as one signed integer in units of 2^-266. It rounds the absolute value by exact integer division and a remainder test. This reference neither invokes host floating-point operations nor replicates the hardware alignment network. Twenty-three hand-derived encodings anchor the oracle for exact cancellation, tie cases, tiny products, overflow, the minimum normal and unsupported inputs.

The deterministic run offered 45,739 operations across 46,104 clocks. A midstream reset discarded three slots. [The bench](tb_bf16.sv) compared all **45,736 remaining results and flags** and checked validity on every clock. Inputs included 16,000 raw random bit triples, all 16,384 pairs of BF16 fractions at unit exponent with opposing addends, 9,216 alignment cases, 4,116 exponent boundary cases and the 23 directed examples. These counts describe the finite test set. They do not prove correctness over all bit patterns.

| Observed output class | Count |
| --- | ---: |
| Exact | 20,229 |
| Inexact normal | 22,409 |
| Underflow | 48 |
| Overflow | 2,674 |
| Unsupported | 376 |

Replacing ties-to-even with round-half-up, discarding the alignment sticky bit or suppressing unsupported-input handling each caused an arithmetic mismatch in a separate simulation. Generic Yosys 0.72 synthesis with ABC disabled reported 2,075 primitives and zero structural problems. The count excludes instruction scheduling, data movement, the register file, operand reuse, tensor tiling, memory, clock distribution and physical routing. A lane count scaled by this figure alone cannot establish chip area, achievable clock rate, power or application throughput.
