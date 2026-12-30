# Exploratory X288 RTL

These are separate hardware experiments from the earlier X288 design work.
The directories contain 46 SystemVerilog source files and one lookup header.
There are 51 module declarations and 49 distinct module names. Three independent
placement experiments intentionally use the same top name, `window`.

The original RTL here falls under the repository's Apache License 2.0. The
collection preserves 43 design files and one header from the early hardware
tree, the v0.5 request endpoint and the v0.6 head-sharing block. The remaining
source is a two-row specialization of the original replay front end. Earlier
testbenches, simulator output, synthesis reports and third-party tools are
excluded. No private inputs or downloaded weights are required.

## Find a block

| Area | Entry points | Scope and dependencies |
|---|---|---|
| Integer arithmetic | [dot128](dot128.sv), [dot128_dual](dot128_dual.sv) | Signed 128-element dot product, plus a two-plane recombination path. The default uses four lanes. |
| Floating point | [add](add/), [addpipe](addpipe/), [mul](mul/) | Binary32 addition, pipelined addition and multiplication. Read the source comments for rounding and special cases. |
| Block arithmetic | [fp4](fp4/), [scale](scale/), [lane](lane/), [activity](activity/) | E2M1 dot products, block scaling, an integrated lane and a wrapper for operand-isolation experiments. |
| Control | [ar0](ar0/), [dispatch](dispatch/) | Four-lane instruction sequencer with local memories, and a separate eight-destination dispatcher. |
| Panel storage | [banks](banks/), [sram](sram/) | Address mapping and three logical memory organizations. The RTL uses inferred arrays. |
| Projection | [cluster](cluster/), [replay](replay/), [replay4](replay4/) | Processing elements and arrays, four-page replay, descriptor handling and a buffered bridge. The bridge uses [front_wide.sv](replay4/front/front_wide.sv). |
| Result routing | [tail](tail/), [rowpacket](rowpacket/) | Eight-way reduction and a bounded cluster island, plus independent sender and receiver blocks for a fragment of 64 rows. |
| Key and value transport | [kvstream](kvstream/) | INT6 encoding with binary16 scales, packing, a queue, unpacking and decoding. Each 128-component record occupies 102 bytes. Memory traffic between read and write channels is external. |
| Attention arithmetic | [attention](attention/), [softmax](softmax/), [value](value/) | Shared FP4 and BF16 products, two-pass fixed-point softmax, and a weighted-value experiment. The softmax score source must supply the replay. |
| Complete head | [head128](head128/), [interfaces](interfaces/) | One 128-component query over groups of 16 positions, up to 1,024 positions. The endpoint exposes request and response ports. The separate `kv_share` wrapper feeds a group of heads. |
| Placement wrappers | [place](place/) | Choose exactly one of `window.sv`, `pe_window.sv` and `pe_retimed.sv` per compilation. These are isolated sliding-window experiments. |

## Offline check

Put Icarus Verilog on the executable search path. From this directory run

```text
python -B check.py
```

The script uses only the Python standard library. It runs one compiler at a
time with `-g2012 -Wall -tnull`, an explicit top and the local softmax include
directory. It checks all 32 lookup entries against the rounded Q1.30 knots
of the exponential approximation. It also checks that the two-row replay
front end differs from the original only in its name, output widths and
array binding. There are no unresolved module or include dependencies
in the configurations below.

The recorded local check with Icarus Verilog 13.0 passed **58 elaborations
with zero compiler warnings**.

| Configurations | Count |
|---|---:|
| Each module outside the placement directory selected as a top | 48 |
| Direct SRAM for `xcluster`, two rows for `replay4_wide`, broadcast for `ar0`, one and two lanes for `att_pe` | 5 |
| Three modes of `place/window.sv` (default, `SHORT`, `LANE`) and two other placement wrappers | 5 |

To bound memory, the check sets `D=2` for `xcluster`, both replay arrays,
both replay front ends and `x288_island`. It also sets `LANES=2` on the
island. The bridge already defaults to this small geometry. Other parameters
use their source defaults unless listed above.

## Limits

This check parses and elaborates the selected hierarchies. It does not run
functional simulation, prove numerical equivalence, synthesize a netlist,
check timing or validate a physical design. The larger default arrays have
not been elaborated by this check. Clock-gating models need technology-specific
implementation and verification. Storage ports, descriptor producers,
external memory and host interfaces require integration. These experiments
do not establish an integrated accelerator or hardware performance for the
software benchmarks.
