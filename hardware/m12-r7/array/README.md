# R7 signed DOT2 array

[m12_array.sv](m12_array.sv) groups 256 unmodified mixed-precision R5 cores into 32 logical islands of eight. Each island is a generate scope. The controller issues only LOAD and DOT2 on context zero. There is one shared clock, one transaction in flight and no local SRAM or dispatcher in this block. Synthesis may remove unused functionality.

## Transfer contract

* Assert synchronous active-high reset before use. Reset cancels every pending beat and reply.
* Present 1 to 32 beats per vector. Assert `in_valid` independently of `in_ready`. Hold both operands and markers until a rising edge with both signals high. Mark the first beat with `in_first` and the last with `in_last`. A one-beat vector sets both.
* Lane `8*i+j` belongs to island `i`, core `j`. Lane zero occupies the low 16 bits of each operand and the low 32 bits of the reply. Each beat adds the two corresponding signed byte products to that lane's wrapping 32-bit accumulator.
* The first valid cycle issues an implicit zero LOAD. With continuous valid, the first DOT2 follows four clocks later and subsequent DOT2 commands issue every four clocks. With the sink ready, the output transfers five clocks after the final DOT2. The R5 response FIFOs hold the complete vector stable while blocked. The next vector can start after this transfer.
* Discard the whole output if `out_fault` is set. Faults include an incorrect first marker, more than 32 terms, R5 flags or unexpected reply tags. A missing last marker needs a later last beat or a reset. The array has no timeout or recovery for a nonresponding core.

## Replay

Run from this directory. The offline Python check reconstructs the inputs, scalar reference, cycle counts and hashes. The RTL replay also compares every returned bit and all counters against those expectations.

```sh
python audit.py
python audit.py --rtl
```

[tb.sv](tb.sv) observes each core's actual acceptance and opcode as well as the wrapper's `dot_fire`. Stimuli cover signed extrema, deterministic pseudorandom data, source gaps, blocked replies, resets during computation and during a held reply, malformed markers, excess length and two single-pin parity injections. The two resets cancel transactions. Thirteen vectors retire, including five flagged vectors. [results.json](results.json) records 36,096 DOT2 and 3,840 LOAD acceptances across 791 testbench clocks, including reset, fault cases, idle cycles and stalls. Icarus 13 on Windows and Icarus 12 on Linux agreed.

For a structural check with Yosys, run the following command. The hierarchical check passed with Yosys 0.72. This check covers elaboration and process lowering. Timing, routing and power remain unmeasured here.

```sh
yosys -p 'read_verilog -sv r5/m12_bf16_mac.v r5/m12_core.v m12_array.sv; hierarchy -check -top m12_array; proc; opt; check -assert; select -assert-count 256 m12_array/t:m12_core; stat'
```

## Provenance

The [R5 subset](r5/) copies `rtl/m12_core.v` and `rtl/m12_bf16_mac.v` byte for byte from the R5 dependencies in `X288-M12-R6/rtl/r5/`. The original [license](r5/LICENSE) and [notice](r5/NOTICE) accompany them. Other assets mentioned in the notice belong to the original R5 distribution. The four SHA-256 digests in [audit.py](audit.py) match that subset's R5 manifest. Preserve LF endings on checkout.
