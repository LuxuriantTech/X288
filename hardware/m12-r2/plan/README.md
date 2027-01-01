# Q2 complete outline and interconnect reservations

[Plan stream](M12-Q2-plan.gds) · [Link windows](links.csv) · [Layer map and counts](results.json)

**This is an abstract 22 × 20 mm chiplet drawing. No layers are suitable for mask generation.** Layer numbers are arbitrary. View at 1 nm database units. The access plan uses the die study's 1,170 rectangles, all 64 core sites, 12,160 bank envelopes reflected into Q2 and all 96 channel-to-tap assignments from the striped NoC case. It does not merge the much smaller standard-cell trial in `../physical/` into the chip.

## Data paths

Each router receives a 300 µm square overlay centered on its tile. It marks terminal access over compute logic. Real router cells, buffering, power and access vias still need legal placement. The 112 nearest-neighbor connections, 12 routes from the HBM controllers and one from each of the host and two die adapters make 127 full-duplex links. Eight channels enter each HBM tap. The tap ends at the controller, before the PHY boundary.

A 64-byte flit equals 512 parallel bits in this experiment. Each direction adds a trial 32 wires for framing, checks and flow control. Every bundle has 1,088 independent straight rectangles. Horizontal runs are on layer 200 and vertical runs on 201. For scale only, the [GT2N](https://github.com/azadnaeemi/GT2N) frontside technology view lists M10 and M11 at 56 nm width and 112 nm pitch. Selecting every other track occupies 243.544 µm within the 300 µm aperture. Same-layer bundle envelopes never intersect. Each link ends at a router or adapter boundary, with no switch fabric or vias inside the overlay. This requires unobstructed upper metal over SRAM and logic. The 2.33 mm longest connection needs a repeater, crosstalk and latency study. The simulation's one-tick transfer is unverified.

## BF16 footprint test

Layer 152 repeats the measured **outline** of the isolated lane. Each of the 128 matrix regions carries 64 columns and 16 rows. The [generator](plan.py) reads the [lane DEF](../physical/lane/routed.def.gz) directly and checks the 131,072 placements in die coordinates. The outlines occupy 46.63 mm². The rectangles omit all cells and wires inside the lane. This test assumes one isolated lane per slot, with no evidence of working reductions or accumulator feedback in an array.

The 18.858 × 18.864 µm outline is on a 21.000 × 20.736 µm pitch. Each array origin aligns to 42 nm in X and 288 nm in Y. Minimum half-gap is 936 nm. The actual legal gap for power straps, data buses and pin access is unknown. Requiring 1,000 nm on every side would limit an unrotated regular grid in 1,416.194 × 333.722 µm to 67 × 15 = 1,005 instances, even without site snapping. That is 19 fewer than required. The unit tests reject the wider halo at the selected pitch and a reduced region height.

**Layer 153 is an alternative to layer 152.** View one layer at a time. It uses the [compact feedback circuit](../rtl/feedback/README.md) at 18.942 × 18.864 µm on the same pitch, for a total of 46.83 mm². The two layers represent the same 131,072 slots. Both satisfy the 936 nm check. An earlier 22.218 × 22.176 µm feedback outline fails even at zero clearance. The feedback variant includes local state with different sharing semantics from the planned accumulator banks. Neither layer includes reduction trees, connections between instances, timing paths across the array or power distribution.

## Clock paths

Alternately bisect the grid on X and Y. The 126 centerline branches reach 64 router centers at 13.695 mm from the internal root. Root feed, local trees, clock buffers, shielding and electrical matching remain open. Equal geometry gives no skew guarantee. Layers 210-212 are guides. The PDN reservations have no continuous power mesh. There is no physical link from the PLL or package supply to a cell.

## Reproduction

Run `python -B -S plan.py` to recreate the ledger and compare the binary hash. With KLayout Python 0.30.14 available, `python -B plan.py --read-gds` reopens the stream, resolves its hierarchy and compares all 413,968 boxes against the independent inputs. Use `--build` on a copy to regenerate the GDS and tables. The stream omits timestamps. Labels are for navigation only.
