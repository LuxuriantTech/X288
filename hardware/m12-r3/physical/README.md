# Replaying the four physical experiments

[Results](results.json) · [21 clock tests](periods.json) · [All attempts](trials.json) · [DEF checker](check.py) · [Timing and routing flow](replay.py)

This directory archives outputs from a predictive academic kit. The scope is a standard-cell timing and geometry experiment. The design clock, port assumptions and cell library differ from a characterized production implementation.

## Trial control

The [pinned GT2N source](https://github.com/azadnaeemi/GT2N/tree/6d28c1ec62142af6b84e3b5c2dd1b9c30f8b433a) provides the six-track W31 LVT library, TT at 0.7 V and 25 °C. The seven platform inputs and their exact digests are in [replay.py](replay.py). No library or external tool binary is distributed. The reference toolchain used Linux x86-64, Yosys 0.33, OpenROAD 26Q4-5229-g4460b8d2ae with two threads, Icarus Verilog 12 and Python 3.12. Tool and platform changes can alter placement and routing.

Each design directory includes the final DEF, mapped Verilog, SDC, gate trace, extraction log, worst paths, electrical and marker reports, routing excerpts and digests of the decompressed files. Empty reports are retained. The names are [core](core/), [tile](tile/), [control](control/) and [engine](engine/). The last two also preserve the first anchored extraction. The R3 engine records the first repair before the final timing-guided pass. The original global estimates in `paths.rpt` refer to the uncorrected anchored stage for these two runs.

Setup and hold uncertainties are 45 and 15 ps. [The extraction script](extract.tcl) reopens the routed DEF with the 21-metal view expected by [OpenRCX](https://openroad.readthedocs.io/en/latest/main/src/rcx/README.html). It extends the clock rule to unused backside layers only after rejecting any such wire in the routed input. Each SPEF is regenerated and read back. The connectivity checks allow unannotated outputs only for clock loads or genuinely unloaded single-terminal nets.

## Experimental sequence

1. C1–C3 map the four-context mixed core. C1 fails hold and C2 fails the 5% setup shift. C3 passes both. T1–T3 fail setup, T4 passes and the experimental T5 first-pair logic misses hold. Only the T4 RTL is part of the tile release.
2. B1–B3 start at the R2 corrected layout. The [stripper](strip.py) removes ordinary routes. Blanket padding and moving only hold chains leave global overflows of 8,679 and 43,200. E1–E3 try local padding, unanchored spreading and hold-only movement on R3. E1 leaves two overflow units, E2 hits the buffer limit and E3 leaves 21,681 units. E1 supplies its earlier clock-tree checkpoint to E4.
3. B3 and E4 anchor 8,337 and 10,031 instances respectively. [The placement pass](anchors.tcl) freezes clocks and flip-flops, distributes the combinational logic with one site of padding per side, releases the anchors and repairs hold after global routing. Both first routes reach zero supported markers. Independent inspection still finds 171 and 217 buffers facing the wrong row direction.
4. B4–B5 and E5–E10 expose DRT-1231 pin access errors. The affected row origins recur at 58,752, 129,312 and 199,872 database units. [The repair script](eco.tcl) fixes existing locations, aligns orientations and removes the ordinary wires incident to the three rows or flipped cells. Coordinates are specific to these designs. B6 restores access with the original logic. E11 adds 78 buffers to reach +1.409 ps hold at nominal conditions but misses hold at 3% and 5%.
5. E12 adds 124 buffers under an artificial ±5% cell delay shift with a 6 ps repair target. The flow restores the unshifted E11 SDC before the final extraction and [stress sweep](stress.tcl). Final E12 nominal margins are +737.311 / +8.940 ps. At 5% they are +679.919 / +5.002 ps. All values in this paragraph use the original 3.5 ns constraint.

The 26 entries in the attempt ledger include unsuccessful runs. The ledger summarizes the exploratory stages. Only the four selected implementation paths have complete replay entry points. Refer to the OpenROAD documentation on [placement](https://openroad.readthedocs.io/en/latest/main/src/dpl/README.html), [timing repair](https://openroad.readthedocs.io/en/latest/main/src/rsz/README.html) and [detailed routing](https://openroad.readthedocs.io/en/latest/main/src/drt/README.html).

## Replay outside the source tree

Use a fresh output directory for each command. From this directory in a Git checkout or the expanded release archive, run the following in a Linux shell with the named tools in PATH.

~~~sh
export RUN="$(mktemp -d)"
export GT="$RUN/kit"
python3 -B -S replay.py --platform "$GT" --fetch
python3 -B -S replay.py --platform "$GT" --run core --out "$RUN/core"
python3 -B -S replay.py --platform "$GT" --run tile --out "$RUN/tile"
python3 -B -S replay.py --platform "$GT" --run control --out "$RUN/control"
python3 -B -S replay.py --platform "$GT" --run engine --out "$RUN/engine"
~~~

The explicit fetch downloads a pinned GT2N archive and checks its SHA-256 before reading the required members. When a matching kit already exists, set GT to that folder and omit the fetch. The full flow requires Yosys and its ABC executable, OpenROAD and Icarus. It checks final layout and netlist identities, nominal and shifted worst slacks, endpoint counts, annotation and functional gate traces. A changed implementation must be reviewed independently.

The two smaller experiments were rebuilt from RTL with matching output hashes. For the larger experiments the release verification independently repeated the local repair steps from their routed checkpoints and repeated extraction from the final DEFs. The complete start-to-finish large replay was not repeated a second time. Gate simulation uses functional cell models with no SDF delays. It is separate from static timing.

~~~sh
python3 -B -S replay.py --platform "$GT" --run engine --out "$RUN/cells" --gate-only
python3 -B -S replay.py --platform "$GT" --run engine --out "$RUN/rc" --extract-only
script="$PWD/reclock.tcl"
(cd "$RUN/rc" && X288_PERIOD_PS=2850 openroad -no_init -threads 2 -exit "$script")
~~~

For the 5% period sensitivity, make a **separate copy** of the extraction output directory, append the following two lines to that copy of `global.sdc`, and repeat the last command inside the copy.

~~~tcl
set_timing_derate -cell_delay -early 0.9500
set_timing_derate -cell_delay -late 1.0500
~~~

The checker verifies period coverage, signs, failure counts, invariant hold and setup changes within 0.003 ps of the expected period delta. The 2.85 ns shifted test has +29.919 ps setup and +5.002 ps hold. At 2.80 ns the shifted setup slack is −20.081 ps. A 1 ns period misses 4,744 nominal setup endpoints. Artificial cell shifts are sensitivity tests, with no characterized process or wire variation.

## Interpretation limits

Zero supported markers leaves skipped V1–V8 enclosure checks, connectivity signoff, antenna, power distribution, voltage drop, electromigration, filler and density work unresolved. The experiments have no full chip, production standard-cell decks, SRAM, HBM training, I/O pads or board timing. Do not convert a timing pass into peak throughput or a manufacturing claim.
