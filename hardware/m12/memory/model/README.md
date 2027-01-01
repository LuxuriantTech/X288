# X288 memory model

The 20 × 48 GB scenario has a 71.68 TB/s pin-rate ceiling. At an assumed 75% HBM efficiency it can supply 53.76 TB/s to evenly balanced local readers. The same stacks supply at most **16 TB/s** to readers that access every quadrant equally over the specified 2 × 2 mesh. Array placement can therefore matter more than stack count.

These are analytical scenarios for one GPU with four compute quadrants. No row represents measured hardware performance, a guaranteed memory product or a package feasibility result. The 64 GB stack in particular is conditional. Pin rates, densities, link rates and the 10% capacity reserve are design inputs.

## Reproduce

Run from the X288-Memory root using Python 3.11 or later. No third-party packages, network access or GPU are needed.

```sh
python -B model/test_memory.py -v
python -B model/memory.py --check
```

The check regenerates all five files in memory and compares their UTF-8 bytes with the saved versions. To refresh the data after changing an assumption, run `python -B model/memory.py`. The output is deterministic.

| File | Contents |
| --- | --- |
| [results.json](results.json) | Assumptions and all four tables |
| [variants.csv](variants.csv) | Five capacity and pin-rate scenarios in design order |
| [traffic.csv](traffic.csv) | Seven traffic patterns at 60%, 75% and 90% assumed HBM efficiency for each variant |
| [workloads.csv](workloads.csv) | 70 inference and training-state budgets, with exact byte counts |
| [mapping.csv](mapping.csv) | Five address streams per variant with one transaction count per stack |

## Capacity and bandwidth

For model fit, 1 GB is 10⁹ bytes and the usable budget is exactly 90% of nominal capacity. The reserve is a planning allowance for other memory consumers. A workload can still exceed the available space if scratch storage or runtime allocations exceed that allowance. The binary RTL aperture is separate.

Each stack has 2,048 data pins. Multiply stacks × pins × Gb/s per pin and divide by 8,000 to obtain decimal TB/s. The pin rate already counts transfers. No extra clock multiplier is applied.

| Configuration | Rate per pin | Nominal GB | Budget GB | Peak TB/s | Local at 75% | Uniform at 75% |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 × 36 GB HBM4 | 10 Gb/s | 288 | 259.2 | 20.48 | 15.36 | 15.36 |
| 12 × 36 GB HBM4 | 10 Gb/s | 432 | 388.8 | 30.72 | 23.04 | 16 |
| 12 × 48 GB HBM4E | 14 Gb/s | 576 | 518.4 | 43.008 | 32.256 | 16 |
| 20 × 48 GB HBM4E | 14 Gb/s | 960 | 864 | 71.68 | 53.76 | 16 |
| 20 × 64 GB HBM4E, conditional | 14 Gb/s | 1,280 | 1,152 | 71.68 | 53.76 | 16 |

### Traffic model

Number quadrants 0, 1 on the top row and 2, 3 on the bottom row. Each neighboring pair has an aggregate **2 TB/s in each direction**. Directions are independent. There are four physical edges and eight directed links. Every requester consumes one quarter of total read payload. A response travels from memory to the requester, first horizontally and then vertically.

For a proposed payload rate, multiply by each stack's share of bytes and by each directed link's share. The two-hop routes consume bandwidth on both links. The effective rate cannot exceed either the assumed per-stack payload rate divided by the busiest stack share or the directional link rate divided by the busiest link share. If no bytes leave a quadrant, the mesh bound is absent. The lower bound on resource capacity determines the reported payload ceiling.

| Placement | Memory homes for each requester | 20 × 48 GB at 75%, TB/s |
| --- | --- | ---: |
| `local` | Own quadrant, balanced stacks | 53.76 |
| `local_75pct` | 75% local and 25% split evenly among the other three | 48 |
| `uniform` | 25% from each quadrant, including the local one | 16 |
| `opposite` | Across the diagonal, two hops per byte | 8 |
| `home0` | All reads served by quadrant 0, balanced within it | 4 |
| `stack0` | All reads served by one stack in quadrant 0 | 2.688 |
| `one_per_quadrant` | Local reads concentrated on one stack per quadrant | 10.752 |

For a symmetric remote fraction *r* split equally among the three other quadrants, each directed edge carries *r*/6 of the payload. Uniform traffic therefore needs 6.72 TB/s per direction per edge to deliver 53.76 TB/s. With 2 TB/s links the local fraction must reach at least 77.68% for that aggregate rate. This threshold assumes balanced stacks. A single hot quadrant can still saturate one link.

The model assumes steady read traffic, ideal arbitration and no additional router or endpoint bottleneck. It omits request packets, protocol overhead, writes, queuing, cache filtering, refresh timing, thermals and compute limits. The three efficiency assumptions explore sensitivity. Actual sustained performance requires measurements or a validated timing model.

## Workload budgets

The Qwen3-8B scenario follows the dimensions and mixed W4 storage in X288 v2.5.0, specifically `shape.py` and `engine.py`. Its 36 layers use width 4,096 and feed-forward width 12,288. Independent input and output vocabulary matrices each have 151,936 rows. The model counts 8,190,735,360 parameters. The W4 layout uses 4-bit transformer matrices with one FP16 scale per 32 weights, 8-bit vocabulary matrices with one FP16 scale per 128 weights, and FP32 norms. Together they occupy 5,172,334,592 bytes. The separate BF16 scenario charges two bytes per parameter.

The hypothetical dense 405B model has exactly 405 billion parameters and 126 layers. Its simplified W4 estimate applies one FP16 scale per 32 weights throughout. That is 0.5625 bytes per parameter or 227.8125 GB. BF16 weights use 810 GB. Exact runtimes may retain more tensors at higher precision.

Both scenarios assume eight key/value heads of width 128 and a BF16 KV cache. For one sequence, KV bytes equal layers × positions × 2 tensors × 8 heads × 128 elements × 2 bytes. The 8,192, 32,768 and 131,072 positions are storage scenarios. They make no claim about supported context length or inference quality.

- At 131,072 positions the 405B-like model needs 67.646 GB of KV storage. With W4 weights the total is 295.458 GB. The 12 × 36 GB tier is the first to fit the budget.
- With BF16 weights and 32,768 positions the same model uses 826.911 GB. At 131,072 positions it uses 877.646 GB, exceeding the 20 × 48 GB budget by 13.646 GB.
- Training states use 16 bytes per parameter, for example two bytes each for model and gradient, four for master weights and eight for two optimizer moments. Qwen3-8B needs 131.052 GB and the 405B-like model needs 6,480 GB before activations, scratch space or communication buffers. A state budget alone cannot establish that training fits.

`kv_sequence_ceiling` is the integer number of complete equal-length KV caches that fit after loading one set of weights. The two scan-time columns divide one complete weight read plus one KV cache read by the corresponding 75% payload ceiling. These are minimum times for that specified byte sweep. They do not predict token latency or throughput. Actual execution can skip, reuse or reread data. Blank CSV cells and JSON nulls denote inapplicable quantities or a scan that exceeds the budget.

## Binary address map

The RTL reference accepts a 41-bit byte address. Each quadrant has *S* stacks (2, 3 or 5). Each stack spans *C* GiB (36, 48 or 64), where 1 GiB is 2³⁰ bytes. This uses all decoded offsets while keeping decimal fit budgets conservative. The 8 × 36 example has 309,237,645,312 addressable bytes in the RTL model and a separate 259,200,000,000-byte fit budget. The mapper rejects negative addresses and every address at or above 4 × *S* × *C* × 2³⁰.

```text
quadrant   = addr[22:21]
seq        = (addr[40:23] << 13) | addr[20:8]
slot       = seq % S
stack      = quadrant * S + slot
local_byte = (seq // S) * 256 + addr[7:0]
```

The inverse recovers the quadrant and slot by dividing the global stack number by *S*. It reconstructs the stripe index from the stack-local line number times *S* plus the slot, then reinserts the quadrant bits and original byte offset. Each 2 MiB page belongs to one quadrant. Within a page consecutive 256-byte stripes rotate through its local stacks.

The stress cases start at zero and count one aligned 256-byte transaction per access. A contiguous stream spanning *S* × 8 MiB gives exactly 8,192 hits per stack. A stride of *S* × 256 bytes inside one page hits only one stack. Visiting 2 MiB page heads advances the slot by 8,192 modulo *S* after four pages. This locks onto one slot per quadrant with two stacks, while three and five stacks cycle through every slot. An 8 MiB stride also fixes the quadrant. These are deterministic address counts, independent of the mesh placement scenarios.
