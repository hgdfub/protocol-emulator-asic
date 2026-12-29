# Where things are

The directories below keep the names they have in the repository this one was assembled from: records, scripts and
hashes name those paths. The selected files are byte for byte the files of that repository, with three exceptions:

- the pages in `docs/public/`, whose comments were removed, and the copies of two of them, `README.md` and
  `docs/info.md`, whose links were adapted too;
- the files that `PUBLIC-EDITS.tsv` lists as edited, one line of `docs/specs/isa.md` among them; the list gives the
  number of lines and SHA-256 hashes, and no line of these files was added or removed;
- the files written for this repository: `INDEX.md`, `NOTICE`, `PUBLIC-EDITS.tsv` itself, and the five that it lists
  as written; `.gitignore` is a Tiny Tapeout template's without two of its lines.

The top level also has the layout Tiny Tapeout expects (`info.yaml`, `src/`, `test/`, `docs/info.md`, `gds/`, `lef/`,
`gl/`, `.github/workflows/`).

Labels such as `W9-185`, `W11-INTEG` or `W9-Q35 (a)` inside the files are working labels of that repository. They
are not part of any claim made here. Where a file names a path that is not in this repository, the path belongs to
that repository as well.

Two points that the specifications still leave open are settled:

- FOLLOW is not in the RTL: the constant FOLLOW_RTL is 0 (`hw/README.md`). `docs/specs/isa.md`, sections 1.10 and
  8.11.1, still says that this will be decided.
- BOOT tapes are not replayed: the replay tool reads STREAM tapes only. The check that `docs/specs/tape.md` defers in
  section 13.4 and in open item 8 was therefore not made.

| Looking for | Path |
|---|---|
| Overview and documentation | `README.md`, `docs/public/` |
| Tiny Tapeout datasheet page | `docs/info.md` |
| Specification (instruction set, tape) | `docs/specs/isa.md`, `docs/specs/tape.md` |
| Chip source (Hardcaml) | `hw/rtl/`, `hw/isa/`, `hw/gen/`, `hw/README.md` |
| Generated Verilog as hardened (design ID written) | `src/protoemu_chip.v`; the same bytes are at `docs/plans/w7-a3/P/protoemu_chip.v`, where scripts read them |
| Generated Verilog as the generator writes it | `tt/src/protoemu_chip.v` |
| Tiny Tapeout wrapper and project file | `src/`, `tt/src/`, `info.yaml` |
| Hardened layout, abstract, gate-level netlist | `gds/`, `lef/`, `gl/` |
| SHA-256 of the hardened files | `docs/plans/w9/w10h/w10/tt_submission.sha256` |
| Harden reports (timing, density, DRC, LVS) | `docs/plans/w9/w10h/w10/key/`, `docs/plans/w9/w10h/w10/summary.txt` |
| Harden inputs and scripts | `tt/harden/`, `env/harden/`; the SRAM macro views, the classifier of the named exceptions and the source of the power grid script: `probe/sram/` |
| Official workflows and their test | `.github/workflows/`, `test/Makefile`, `test/tb.v`, `test/test_protoemu_gl.py`. `.github/workflows/gl-smoke.yaml` was written for this project and is not a Tiny Tapeout workflow |
| RTL tests, SRAM models | `test/rtl/`, `test/models/` |
| Formal properties | `test/formal/` |
| Reference model | `model/` |
| Assembler, model runner | `tools/asm/`, `tools/modelrun/` |
| Record, decode, replay | `tools/ditto/` |
| Checks made after the freeze (draw, RTL unchanged, autonomy) | `tools/gd/` |
| Firmware | `fw/` |
| Host side (SPI interface, host model) | `fw/host/`, `test/host/` |
| Judges: the programs, third-party parts | `test/judges/`, `test/vendor/` |
| UART, SPI and I2C rows: lists, bench | `docs/plans/w7-a2/gc/` |
| USB rows: lists, bench, judge | `docs/plans/w9/u/usbgc/` |
| Later protocols, per judge: profile, row lists, bench | `docs/plans/w11/judge-*/PROFILE.md`, `docs/plans/w11/judge-*/lists/`, `docs/plans/w11/judge-*/bench/` |
| Demonstrations: the one command | `docs/plans/w11/ditto/run-demos.sh` |
| Demonstrations: scripts and expectations | `docs/plans/w11/ditto/d1/`, `docs/plans/w11/ditto/d3/`, `docs/plans/w11/ditto/b7/` |
| Recordings the demonstrations replay | `docs/plans/w7-a3/`, `docs/plans/w7-a5/`, `docs/plans/w9/q28r/` |
| The two draws (beacons, derivation, check script) | `docs/plans/w9/gd/draw/`, `docs/plans/w11/tierd/order/`, `tools/gd/draw.py`, `tools/drand/` |
| Census tool of the decoder library | `tools/census/` |
| Round 2: rules, list of decoders, guesses | `docs/round2/` |
| Tutorial example (SSI) | `fw/ssi/`, `docs/plans/w11/fw-ssi/`, `docs/plans/w11/judge-ssi/` |
| Image recipes and pinned versions | `env/hdl/`, `env/judge/`, `env/drand/`, `env/versions.env` |
| Lockstep comparison, coverage, random stimulus, gate counts | `tools/lockstep/`, `tools/coverage/`, `tools/rs1/`, `tools/gates/` |
| Licence and third-party notices | `LICENSE`, `NOTICE`, `test/vendor/THIRD_PARTY.tsv` |
| Files edited or written for this repository | `PUBLIC-EDITS.tsv` |
