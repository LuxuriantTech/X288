# X288 M12 R2 / Q2 network study

**Keep four HBM taps per stack as a routing experiment.** On this scaled synthetic mesh, spreading the same 96 channels over 12 boundary routers reduces completion time by 13.89% for balanced reads, 3.69% for inference traffic and 4.93% for full training traffic. The gradient exchange alone takes seven ticks longer. A wider path to the die links merits a separate trial before choosing a layout.

[Machine-readable results](results.json) · [Simulator](mesh.py) · [Tests](test_mesh.py)

![Q2 router sites and the busiest directed edge under identical balanced HBM reads](results.svg)

## What limits the reads

The calibration sends one 64-byte line from each channel to each of the 64 cores, for 393,216 bytes. At H2, 32 channels share router (0, 5) in the concentrated case. X-first routing forces every line bound for the seven other columns over the same eastbound edge. That is **32 × 7 × 8 = 1,792 lines** on a one-line-per-tick path. It is occupied for 99.56% of the 1,800 ticks. Extra FIFO depth alone cannot lower the 1,792-tick service bound.

Striping reduces the highest directed load to 1,024 lines, now from (4, 0) to (3, 0). That edge is busy for 66.06% of 1,550 ticks. The alternative moves slightly more internal traffic, 37,632 hops versus 37,376, and incurs 40,052 input-head ticks blocked by full downstream FIFOs. A count of edge transfers alone would understate the runtime. Both variants deliver the same 6,144 lines exactly once.

| Traffic | Payload entering and leaving the mesh, bytes each | Concentrated ticks | Striped ticks | Fewer ticks |
| --- | ---: | ---: | ---: | ---: |
| Balanced reads | 393,216 | 1,800 | 1,550 | 13.89% |
| Inference | 197,376 | 651 | 627 | 3.69% |
| Full training | 405,888 | 1,622 | 1,542 | 4.93% |

| Training stage | Lines | Concentrated ticks | Striped ticks |
| --- | ---: | ---: | ---: |
| Forward | 1,155 | 212 | 195 |
| Backward | 1,728 | 338 | 290 |
| Gradient exchange | 1,920 | 700 | 707 |
| Optimizer | 1,539 | 372 | 350 |

During gradient exchange each of DX and DY handles 384 lines in **each** direction. Each direction has one 64-byte slot per tick in this scaled experiment. Both arrangements put 345 lines on the same northbound edge entering DY. The striped run spends 45,943 input-head ticks waiting for downstream space. Its 707-tick completion time includes contention and drain. The 384-tick endpoint bound is only a minimum.

## Physical comparison and scope

The design target of 12.8 Gb/s per data signal across 2,048 signals gives **3,276.8 decimal GB/s per stack** and **9,830.4 GB/s for Q2**. Dividing by 32 channels and 64 bytes per line gives a convenient 1.6 GHz reference tick. This unit conversion assumes a raw transfer every tick. No clock has been closed. The 64 sinks alone can accept only 4,096 bytes per tick, equivalent to 6,553.6 GB/s, even with unlimited links.

The balanced-read payload divided by elapsed ticks is 218.45 or 253.69 bytes per tick. At the reference scale this corresponds to 349.53 or 405.90 GB/s, only 3.56% or 4.13% of the three-stack pin ceiling. These are finite-burst results with a complete drain. For mixed traffic, the JSON counts only HBM reads plus writes when computing the HBM fraction. Each line crosses one HBM endpoint at most. Ingress and egress are two observations of the same delivered payload.

The study covers one die, Q2, where the host is enabled. The [R2 tile centers](../die/tiles.csv) put C00 in the northwest and C63 in the southeast. Router coordinates start at the southwest corner, increasing east and north. The nearest routers to the six active [interface centers](../die/interfaces.csv) are H0 (6, 0), H1 (1, 0), H2 (0, 5), DX (7, 3), DY (3, 7) and HOST (0, 1). The alternate model attaches successive groups of eight channels to four routers along each HBM edge. It gives H0 columns 4 through 7, H1 columns 0 through 3, and H2 rows 4 through 7. Physical PHY positions stay fixed. The cost and latency of reaching four routers from a PHY remain open.

## Cycle and traffic contract

Each directed mesh edge transmits one 64-byte packet per tick. Routers use dimension order, first X then Y. Each of 224 directed inputs and 163 local sources has a four-packet FIFO, for 387 FIFOs and 99,072 bytes of payload capacity excluding metadata. Sources comprise 64 cores, 96 HBM channels, two neighbor links and one host. The router can switch independent outputs simultaneously. A single input head can block packets behind it.

At each tick the simulator samples heads and free slots before any movement. A full input returns credit on the following tick. Each available output grants one requester by rotating priority. Source admission and destination delivery each take a tick, so a single packet crossing 14 edges takes 16 ticks. A channel can inject a read or accept a write in a tick. Contending reads and writes alternate. Core, host and die-link endpoints can send and receive simultaneously.

The immutable offered trace sits outside the bounded network. A producer retains its next line while admission is blocked. Latency begins at the offered tick, including that wait. Producers never drop or reorder a request. Stage barriers drain every FIFO, then reset arbiters. The comparison holds packet IDs, release times, sources, destinations, buffer capacity, service widths, routing and arbitration rules fixed. JSON includes trace digests, every endpoint byte count, nearest-rank latencies, maximum occupancy, blocked input ticks and the final drain interval. Blocked counters sum across ports, so they can exceed elapsed ticks.

The calibration offers one line per channel per tick for 64 ticks. Each channel visits all cores in a permuted order. Other stages use rounds spaced 16 ticks apart. The tuple below gives reads, writes and bidirectional peer exchanges per core per round. Each peer exchange contributes two independent lines. The host adds one input per forward round, one output per optimizer round and both for decode.

| Stage | Rounds | Reads | Writes | Peer exchanges |
| --- | ---: | ---: | ---: | ---: |
| Decode | 6 | 5 | 1 | 1 |
| Forward | 3 | 3 | 1 | 1 |
| Backward | 3 | 4 | 3 | 1 |
| Gradient exchange | 3 | 1 | 1 | 4 |
| Optimizer | 3 | 4 | 4 | 0 |

These are synthetic payload schedules. They do not execute a model, train weights, simulate DRAM timing or enforce dependencies between individual reads and writes. DX, DY and HOST terminate locally at scaled ports. Their service widths do not model physical link rates. The model omits request headers, protocol overhead, caches, virtual channels, ECC, wire delay, clocks, power and off-die contention. Measured chip performance, token throughput and training speed remain unknown.

## Reproduction

Run in this directory with Python 3.11 or later and its standard library.

~~~text
python -B mesh.py --check
python -B -m unittest discover -s . -v
~~~

The first command regenerates both the JSON and SVG in memory and compares their bytes. Use `python -B mesh.py --out trial.json` to produce trial.json and trial.svg separately. The simulator checks every packet ID and destination, byte conservation, every directed path load, credit capacity, channel sharing, final emptiness, progress after release and an explicit deadline. Negative tests inject misdelivery, a permanently blocked route, malformed offers and an impossible deadline. The checks cover finite traces and do not prove liveness under arbitrary sustained injection.
