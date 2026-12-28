# tools/coverage — V2 coverage closure report (W4-N)

Contract written 2026-11-19 by W4-N role 乙 (report tool), before the code. Branch `w4`.

| Source | What it gives this tool |
|---|---|
| `model/bins.txt` §1 (bins:27-77) | bin kinds, the case rule, host-error runs and the 11 error DIAG bins |
| `model/bins.txt` §5 (bins:196-224) | FORMAL, EXCL and the conditional list |
| `model/bins.txt` §6 (bins:226-286; additions of 2026-11-28 at bins:287-311) | inputs of the report, where hits come from, R1-R7, META-001; the additions to the inputs, R2 and R7 (C.2, C.14, C.15) |
| `model/bins.tsv` | the 939 bins (`id`, `area`, `description`, `how reached`, `kind`) |
| `tools/lockstep/README.md` H.8 | the harness's per-row coverage hook (`on_row`, `on_end`); the only producer-side interface read |
| W4 plan 定19 and row W4-N (`docs/plans/2026-11-19-w4-plan.md`) | roles: report tool 乙, R6 bad examples 丁, (b)(e) seed shared with 定15 |

Files: `closure_report.py` (the tool, Python 3.11 standard library only), `tests/test_closure_report.py`
(unit tests), this README. Package records: `docs/plans/w4-n/`.

What the tool does not do: it evaluates no predicate (the model side does, H.8); it does not choose the R6 (b)
and (e) bin or case (that needs the v1 §6.2 seed, 定19); it applies no waiver and no conditional ruling (C.7);
it has no option that changes the frozen hash.


## C.1 Command

```
tools/hostguard/hostguard.sh python3 tools/coverage/closure_report.py \
    [--root DIR] [--bins PATH] [--receipts PATH] [--candidates] RUN [RUN ...]
```

- `RUN`: a coverage file (C.3), or a directory: every regular file directly in it whose name ends in `.cov`, in
  name order (not recursive). At least one coverage file in total is required (C.6 check `runset`).
- `--root DIR`: repository root, default `.`. Receipt paths of the receipt list (C.4) are relative to it.
- `--bins PATH`: the bin list, default `DIR/model/bins.tsv`.
- `--receipts PATH`: the proof-receipt list (C.4). Without it every FORMAL bin is FORMAL-OPEN.
- `--candidates`: after a valid report, print the R6 (b) and (e) candidate lists (C.10).

The report goes to stdout. The verdict is the one line that starts with `CLOSURE` (C.9); the exit status
(C.11) repeats it. Every run of the tool prints exactly one `CLOSURE` line, except a usage error (exit 2).

Added 2026-11-19 (step 2, tightening): the tool has no `-h`/`--help` option; `-h` is a usage error (rc 2), so
that no run without a `CLOSURE COMPLETE` line can exit 0. The usage is this section.

Added 2026-12-02 (W6-C3, tightening): options `--manifest PATH` (official mode, C.16) and `--hifdiff PATH` (C.15).
The tables of C.14 and C.18-C.23 are read from `--root` (C.18-C.20 only in official mode). The usage line above
gains them: `[--manifest PATH] [--hifdiff PATH]` before `[--candidates]`.


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (3), D1; `docs/plans/w6-c3/README.md` section 12). In an official report
(`--manifest`) the lists the tool is given are files under `--root`: a `--manifest`, `--receipts` or `--hifdiff` path
whose real path (symbolic links resolved) is not inside the real path of `--root` is INVALID (check `manifest`,
`receipts` or `hifdiff`). A progress view (no `--manifest`) may still read them from anywhere. Added the same day
(ruling W6-57): option `--list-refs` (C.26), which takes only `--root` and `--bins`.


Tightened 2026-12-03 (W6-C3 round 4; review M2, M7; `docs/plans/w6-c3/README.md` section 13). In an official report the receipt list is the file
`tools/coverage/receipts.tsv` that the manifest pins (`pin receipts`, C.16 round 4): `--receipts` and that pin line
come together and name the same file. `--receipts` without the pin line, the pin line without `--receipts`, or
`--receipts` naming another file is INVALID (check `pin`). A progress view (no `--manifest`) may still take any
`--receipts` list. On M7: "no run without a `CLOSURE COMPLETE` line can exit 0" and the rc table of C.11 are about
reports, that is every run without `--list-refs`. A `--list-refs` run (C.26) is not a report: it prints no CLOSURE
line, and its rc 0 means only "every listed file is present"; with a RUN argument or a report option it is a usage
error (rc 2). Its exit codes are kept this round (`docs/plans/w6-c4/job2.sh`, which this round may not edit, reads its
rc 0); separate codes are a question for the main session.


## C.2 The frozen bin list

Frozen hash (R4), since 2026-12-11 (owner ruling Q11, design v1 §13 S83: REC-022 and REC-077 follow S82): sha256 `411378eca242e9710d2653915e9cd827894824b84396c9af75bc57038a852eef`. From 2026-12-01 to 2026-12-11 (main session's one-word FOL-003 fix after check r3, `docs/plans/w5-spec/check-r3.md` low 1): sha256 `d1708467e78e8dad22211c23ec1071ebfd5233a19f7a6d532f9c17aa940ac5c9`. Earlier the same day (third edit, never tagged): sha256 `1de00421e21fc0125958077f8c3688755cf93c8f592f8adf8692b46dc124b633`
("Changed 2026-12-01" below). From 2026-11-28 to 2026-12-01: sha256 `1891ee2f5d22bd927d9dfc1b6b96a6040416d25f6015e01416c6626062a745b4` ("Changed 2026-11-28" below). Frozen hash at A1: sha256
`b1f4903c11d0505fde1bb4b62f46816b6ad31278982479d041e304383d21b0aa`, the `model/bins.tsv`
of commit 410e510, frozen at A1 (owner ruling 2026-10-04, A1 proposal item 7; isa.md App. B row 374, D.2
"Coverage-bin list"; design v1:472). Where it is recorded: `model/delivery1.txt` line 8 and
`model/takeover-read.txt` line 10 (full hash, "frozen, unchanged"); the freeze commit's own
`model/PROVENANCE.txt` line 25 (prefix `b1f4903c11d0505f`). Recomputed 2026-11-19: `git show
410e510:model/bins.tsv | sha256sum` and `sha256sum model/bins.tsv` at 76b3190 both give the hash above.

The hash is a constant in `closure_report.py` (`FROZEN_BINS_SHA256`). Under R7 a new bin id changes the file and
so the hash; the new frozen hash is then committed in the tool together with the ruling that admits the bins
(and a test). There is no command-line override.

Changed 2026-11-28 under R7 (owner ruling 2026-11-28 on batch W4-2, `docs/plans/2026-11-22-s13-batch-w4-2.md`
section 7, recorded as ruling 93 (6) in `docs/plans/2026-11-19-w4-progress.md`; design v1 §13 change record S67):
the description fields of three bins were rewritten. BEG-040 now states rule (a) of design v1 S59. SHIFT-015
now covers a packet close of any class, a close in phase PID included. WAIT-004 now says T and PS are unchanged,
as isa 7.8.2 says. No id, area, how-reached field or kind changed, the file still has 939 bins, and none of
the three texts adds a "Cases:" list or a range. The new frozen hash is the 2026-11-28 one at the top of this section,
the `model/bins.tsv` of the batch W4-2 commit. It was committed in `closure_report.py` (`FROZEN_BINS_SHA256`)
and in the tests (`FROZEN`) together. The A1 hash stays above as history. The records listed above
(`model/delivery1.txt`, `model/takeover-read.txt`, `model/PROVENANCE.txt`) give the A1 hash and are not changed.
Red first, then green (C.12 command, through hostguard): `docs/plans/w5-spec/coverage-runs.txt`. Not decided (added 2026-11-29 after the independent checks of the batch): whether SHIFT-015's "of any class (PID incomplete included)" states a set under the case rule (bins:60-66), one case per close class (token, data, handshake, special, PID incomplete), or names no set, so that one hit closes the bin; the same question holds for the two situations in BEG-040's parenthesis. It is an owner question under R7 and is settled before a predicate for either bin is written. Decided 2026-12-01: "Changed 2026-12-01" below.

Changed 2026-12-01 under R7 (owner ruling 2026-12-01 on batch W4-2, item 3 of the owner's first message of the W6
session, quoted in `docs/plans/2026-11-29-w6-progress.md` section 授权; design v1 §13 change record S67): the
description fields of six bins were rewritten, and nothing else in the file. SHIFT-015 and BEG-040 are now case
lists in the form the case rule recognises (bins:60-66, a "Cases:" list), which settles the question left open
above. SHIFT-015 has five cases, one per close class: token, data, handshake, special, PID incomplete (a close in
phase PID). BEG-040 has two: the suppressed tick does not set TICKP; a pending tick is not cleared. Each of the
two bins is CLOSED only when every case is hit. FOL-003, PKTX-001, BEG-037 and PKRX-069 now state the batch W4-2
readings that their texts lagged (C.13): FOL-003 the Q72 reading, an ACCEPT with err = 0 leaves ACC* unchanged and
still blocks a clock-recovery re-phase of its cycle (isa 8.11.4, 8.15.5); PKTX-001 OE <- 1 at the first SYNC slot
on VP_A, and with DIFF = 1 also on VP_B (isa 6.2.3, 6.12.2; RD-95); BEG-037 and PKRX-069 the single-ended trigger,
a change of VIS[INSEL[VP_B]] with INSEL as held in d (isa 6.11, B row 356; RD-31). Each of these four states one
condition and is not a case list. No id, area, how-reached field or kind changed; the file still has 939 bins.
The new frozen hash is the one at the top of this section; the 2026-11-28 and A1 hashes stay there as history. It
was committed in `closure_report.py` (`FROZEN_BINS_SHA256`) and in the tests (`FROZEN`) together with the file, red
first, then green (runs 4-7 of `docs/plans/w5-spec/coverage-runs.txt`). None of the six bins had a predicate (each
OPEN 0/? in `docs/plans/w4-runset/binstatus.tsv`), so no result rested on the old texts.
Added 2026-12-01 (main session, after the independent check r3, `docs/plans/w5-spec/check-r3.md` low 1): FOL-003 said
"ACC unchanged" where every isa line it cites says ACC* (isa 7.3.1 case 5; read literally it would mean the NCO does
not count in that cycle). The one word was changed before the tag `s13-w5a`; the hash at the top of this section is
the result, and 1de00421... (never tagged) joins the history. Red first, then green: runs 8-9 of
`docs/plans/w5-spec/coverage-runs.txt`; record section "8.9 主会话补改 FOL-003" of
`docs/plans/2026-11-28-s13-w5a-applied.md`; independent check `docs/plans/w5-spec/check-r3b.md` (PASS).

Checks on the bin list (each failure: INVALID, C.6): the file is readable ASCII with LF line ends; line 1 is
exactly `id<TAB>area<TAB>description<TAB>how reached<TAB>kind`; every other line has 5 non-empty fields; the id
matches `[A-Z]+-[0-9]{3}`; the kind is one of SIM, SIM-OUT, VARIANT, DIAG, FORMAL, EXCL, UNREACH; every id
occurs once; META-001 exists, is the only UNREACH bin.

Corrected 2026-11-19 (step 2; a correction, not an addition): "readable ASCII" above contradicts the frozen file
itself, which holds 11 x U+03BB (Greek small lambda, UTF-8 `CE BB`) in the description or how-reached fields of
SHD-013, SHD-019, SHD-023, LRN-002, LRN-003, LRN-004, LRN-009, LRN-011, LRN-012 and LRN-013 (found by the first
test run: the test fixture's ASCII read failed at byte 82283). Read as written, the check would make every report
on the real bin list INVALID. The rule is now: the file decodes as strict UTF-8, has no CR and no control byte
other than TAB and LF, the last line ends with LF, and the header, id and kind fields are ASCII. Nothing is lost
by the change: `bins-hash` still accepts only the exact frozen bytes. A file that is not strict UTF-8 is a
`bins-format` failure (test `T01Bins.test_bad_utf8_invalid`).


## C.3 Per-run coverage file, format `protoemu-coverage 1`

One file per run, written by the producer (for lockstep runs: the H.8 hook; for SIM-OUT runs: the cocotb
monitors; for model-only runs: the model runner). ASCII, LF line ends, one TAB between fields, no empty field,
no space inside a field. A *word* is one or more characters from `!` to `~` (0x21-0x7E). An *int* is `0` or a
decimal number without leading zeros. Lines after line 1 that start with `#` are comments and are skipped.
Empty lines are errors.

Order: line 1, header lines, `declare` lines, `hit` lines, and an `end` line as the last line.

Line 1: exactly `protoemu-coverage 1`.

Header lines (`key<TAB>value...`); each key at most once unless "repeatable":

| key | fields | required for | meaning |
|---|---|---|---|
| `run` | word from `[A-Za-z0-9._:+-]` | all | run id; unique in the run set |
| `test` | word | all | test (stimulus) name |
| `seed` | word | all | the generator's seed, `-` if the test has none |
| `source` | `lockstep`, `model-only` or `rtl-sim` | all | who evaluated the predicates, and which verdict rule applies (C.5) |
| `build` | NAME, VALUE (two words) | repeatable, all sources | one build constant per line (isa 1.10 names, e.g. `build FIFO_DEPTH 8`); a NAME once per file |
| `model` | word | lockstep, model-only | the model commit the run used |
| `design` | word | lockstep, rtl-sim | the RTL design id or commit |
| `stimulus` | word | optional | stimulus file id (e.g. `path@sha256`) |
| `cycles` | int >= 1 | all | number of cycles (rows, steps) in the run |
| `compared` | int | lockstep | number of rows the harness compared |
| `mismatches` | int | lockstep | lockstep mismatches over the run |
| `judge` | NAME, `PASS` or `FAIL` | rtl-sim, repeatable, at least one | each judge's verdict (host_if reference model, T7 decoder, replay tool, ...); a NAME once per file |
| `verdict` | `PASS`, `FAIL`, `INVALID` or `ERROR` | all | the run's own verdict: lockstep = the harness's result for the run (H.8 `on_end`); model-only = `PASS` iff the run completed; rtl-sim = `PASS` iff the run completed with all judges green |
| `herr` | FROM, TO (ints, or TO = `end`) | repeatable, lockstep and model-only | a host-error window (bins:68-76): FROM is the cycle of the host-error write, TO the first cycle after the next chip reset (where comparison resumes), `end` if the run ends inside; half-open [FROM, TO); FROM < TO <= cycles; windows do not overlap |

A key that the table does not allow for the file's `source` is an error (for example `mismatches` in an rtl-sim
file, `herr` in an rtl-sim file).

Cycle numbering: 0-based position within the run: the run's first cycle (lockstep: its first stimulus row;
model-only: its first step; rtl-sim: its first clock cycle) is 0. Every cycle number is < `cycles`.

`declare<TAB>ID<TAB>CASES` — the bin's declared case list (bins:60-66: "the predicate code declares the bin's
case list"), at most one per ID per file. CASES is one of:

- `none` — the bin has no case list; it has the single case `-`;
- `list:L1,L2,...` — explicit labels, each a word without `,`; at least one; no label twice;
- `range:LO..HI` — integer cases LO to HI inclusive, LO <= HI; either both decimal ints (labels are decimal ints)
  or both `0x` followed by upper-case hex digits of the same width W (labels are `0x` + exactly W upper-case
  hex digits, e.g. `range:0x0000..0xFFFF`, label `0x00A3`).

A case label is valid only in its canonical form (`0xa3`, `0x0A3` or `163` are not labels of
`range:0x0000..0xFFFF`). The hit of a case is named `ID/LABEL` in the report (bins:62).

`hit<TAB>ID<TAB>LABEL<TAB>SEG<TAB>COUNT<TAB>FIRST` — COUNT >= 1 hits of case LABEL of bin ID in segment SEG,
the first of them in cycle FIRST. SEG is:

- `cmp` — outside every host-error window and, in a lockstep run, in a row the harness compared (H.8 "whether
  the row was compared"); in model-only and rtl-sim runs every cycle outside the windows is `cmp`;
- `unc` — lockstep only: outside every host-error window, in a row that was not compared;
- `herr` — inside a host-error window (lockstep and model-only).

Each (ID, LABEL, SEG) at most once per file. FIRST of a `herr` hit lies inside a window, FIRST of a `cmp` or
`unc` hit outside every window. A hit needs a `declare` line for its ID in the same file, and LABEL must be in
that declared list (R4).

`end<TAB>ND<TAB>NH` — ND = number of `declare` lines, NH = number of `hit` lines (truncation guard).

Added 2026-11-19 (step 2, tightening; each is a `format` failure):

- the file's bytes are TAB, LF or 0x20-0x7E only (so a CR of a CRLF line end fails), and the last line ends with
  LF;
- `end` is the last line of the file: no line of any kind, comments included, follows it;
- `compared` <= `cycles`;
- a header line after the first `declare` or `hit` line is an order failure and its value is not used.

Every lockstep and model-only file declares META-001 (bins:281-283: its predicate "is evaluated in every cycle
of every run"); a model-side file without it cannot calibrate the report.

Added 2026-12-02 (W6-C3): `design model-adapter` makes a lockstep run failing (C.16); an official report requires
`stimulus` ending with `md5:<hex>` (C.16); the rtl-sim judge set is C.17. `herr` stays an error in rtl-sim files; how
rtl-sim runs state host-error writes is fixed with their raw form (C.16, W7-W8).

Added 2026-12-02 (W6-C3 round 2; review §3 4; the H.8 writer's change, `tools/lockstep/README.md` H.8.3): header key
`pred`, one value `pred/<name>=<sha256>`, repeatable, lockstep and model-only files only: `<name>` a file name
`[A-Za-z0-9_]+.ml` or `.mli` (the predicate source file relative to `tools/coverage/`, as C.19's `batch` column),
`<sha256>` 64 lower-case hex, each name once per file (else `format`). The writer gives one line per `.ml` and `.mli`
file directly in `tools/coverage/pred/` of the tree it was built from. A file without `pred` lines stays valid in a
report without a manifest; an official report requires them (C.16 `pins`).

Example (lockstep run, two bins declared, one hit line):

```
protoemu-coverage 1
run	d-dir-0001
test	pktx031_sweep
seed	-
source	lockstep
build	FIFO_DEPTH	8
model	419519a
design	abc1234
cycles	5000
compared	5000
mismatches	0
verdict	PASS
declare	META-001	none
declare	PKTX-031	list:SYNC,DATA,EOP,ABORT,RELEASE
hit	PKTX-031	SYNC	cmp	3	1200
end	2	1
```


## C.4 Proof-receipt list

TSV, LF line ends, line 1 exactly `id<TAB>property<TAB>method<TAB>bound<TAB>commit<TAB>date<TAB>receipt`, then one
line per receipt with 7 non-empty fields (bins:234-235):

| field | content |
|---|---|
| `id` | a bins.tsv id |
| `property` | the property proved, free text without TAB |
| `method` | e.g. `k-induction`, `BMC`, `structural script`, free text |
| `bound` | `unbounded`, or `depth=N` (N an int) for a bounded proof |
| `commit` | 7-40 lower-case hex digits |
| `date` | `YYYY-MM-DD` |
| `receipt` | path of the receipt file, relative to `--root`; the file must exist |

A bin may have several lines. A line for a non-FORMAL bin is allowed (support, e.g. the P1 proof for T-011,
bins:190) and is printed but never changes a status.

Added 2026-11-19 (step 2, tightening; each is a `receipts` failure unless noted): bytes TAB, LF or 0x20-0x7E
only, the last line ends with LF, no empty line, no comment line; `date` is a calendar date; `receipt` is a
relative path (not starting with `/`) of a regular file under `--root`. A `--receipts` path that cannot be read is
a `read` failure. "Printed" for a non-FORMAL bin means a `SUPPORT` line (C.9).

Added 2026-12-02 (W6-C3): receipt format 2, the fixed PASS line and what closes a FORMAL bin: C.21. Two identical
lines are a `receipts` failure.


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (3), D1). One path rule for every path the tool reads from a
file (the receipt paths of C.4, C.15's `raw` and `check`, C.16's COV, RAW and `pin` PATH, the record, plant, batch
and change paths of C.18-C.20, C.23's `raw` and its `bm-runs.txt`): the path is relative (does not start with `/`),
has no `.` or `..` component, and its real path (symbolic links resolved) lies inside the real path of `--root`
(C.19's `batch`: inside `--root/tools/coverage`); it names a regular file. Any other path is a failure of the field's
own check, with the words "outside --root" in its detail. Until round 3 a `../`, absolute or symbolic-link path to a
regular file outside `--root` passed (role 丁's R17).


Superseded in part 2026-12-03 (W6-C3 round 4; review L2, L5). The example above of a line for a non-FORMAL bin, "the
P1 proof for T-011", is superseded: T-011 is FORMAL through the reclassification registry (C.14), which the tool reads
since W6-C3 (C.6 "Added 2026-12-02 (W6-C3; implemented)"). In format 2 (C.21) `commit` is no longer free: it is the
40-hex commit staged for the build-machine run whose raw output is the receipt (C.21 round 4). In format 1 it stays
7-40 hex and is compared with nothing; a format-1 line closes nothing (C.21).


## C.5 Which hits count (R1)

A run is *passing* when:

- lockstep: `verdict PASS`, `mismatches 0` and `compared >= 1` (W4 plan 定5 ⑫: a run that compared 0 rows is
  INVALID as a run);
- model-only: `verdict PASS`;
- rtl-sim: `verdict PASS` and every `judge` line `PASS`.

Every other run is *failing*. Its hits are listed (UNCOUNTED, C.9) and never counted. A file whose fields
contradict each other in this way (e.g. `verdict PASS` with `mismatches 1`) is failing, not malformed.

A hit line is *counted* when its run is passing and the bin's kind takes it:

| kind | counted from (source, SEG) | mark when CLOSED |
|---|---|---|
| SIM | lockstep `cmp` | — |
| VARIANT | lockstep `cmp`; model-only `cmp` | `RTL` if every declared case has a counted hit from a lockstep run, else `model only` (bins:46-50) |
| DIAG | lockstep or model-only, `cmp` or `unc`; the 11 error DIAG bins also `herr` | — |
| SIM-OUT | rtl-sim `cmp` | — |
| UNREACH (META-001) | any source, any SEG (only for its status line; any hit at all is INVALID, C.6) | — |
| FORMAL, EXCL | never | — |

The 11 error DIAG bins (bins:72-74): BEG-062, BEG-063, BEG-081, BEG-082, PKTX-031, PKTX-046, PKTX-049, PKTX-050,
PKRX-065, PKRX-080, DIAG-040. Inside a host-error window no other bin counts (bins:74-76, R1).

Every hit line that is not counted (failing run, a source or SEG its kind does not take, a FORMAL or EXCL bin)
adds its COUNT to the bin's `uncounted` column.

Added 2026-12-02 (W6-C3; tightening): a lockstep file whose `design` is `model-adapter` is failing (C.16); an rtl-sim
file lacking a required judge is failing (C.17); in an official report SIM and VARIANT hits come only from the RTL
build, VARIANT bins take model-only hits only with a `variant-model-only` line (C.16), and a bin's hits count only
from an admitted predicate (C.19); every kind is the kind after the registry (C.14).


## C.6 Validity checks (R4 and the format) — any failure: `CLOSURE INVALID`

R4 checks, as bins:260-263 lists them:

| check | fails when |
|---|---|
| `bins-once` | an id occurs more than once in bins.tsv, or the report would not have exactly one BIN line per id |
| `unknown-id` | a `declare` or `hit` line of a coverage file names an id that is not in bins.tsv |
| `unknown-case` | a `hit` label is not in the declared list of its bin in the same file, or the file has no `declare` line for that bin |
| `bins-hash` | the sha256 of the bins file differs from the frozen hash (C.2) |
| `meta-hit` | any coverage file has any `hit` line for META-001, in a passing or a failing run, in any SEG |

Checks the format needs (this contract; bins.txt does not name them):

| check | fails when |
|---|---|
| `bins-format` | a C.2 bins-list check other than `bins-once` |
| `read` | a path given cannot be read, or a RUN directory contains no `.cov` file |
| `runset` | the run set has no coverage file, or two files have the same run id |
| `format` | a coverage file breaks C.3 (line 1, keys, required keys, field counts, words and ints, order, duplicate lines, cycle ranges, windows, SEG allowed for the source, `end` counts) |
| `declare-differs` | two files declare the same bin with different CASES (cases hit / declared would not be defined) |
| `meta-declared` | a lockstep or model-only file has no `declare` line for META-001 |
| `receipts` | the receipt list breaks C.4 (header, fields, unknown id, receipt file missing) |

Each failure prints one `INVALID` line (C.9) naming the check, the file and the line number. An INVALID report
prints no BIN lines and no lists: statuses computed from inputs that failed a check are not a result.

Added 2026-11-19 (step 2, tightening): the location field is `<path>:<line>` with the path as the tool opened it;
line `0` for a failure of the whole file (hash, missing line, `end` missing, `meta-declared`, unreadable); `-:0`
when there is no file (empty run set). An INVALID report prints the COVERAGE-REPORT, TOOL, BINS, RECEIPTS and
RUNSET lines, RUN lines only for coverage files without a `read` or `format` failure (RUNSET counts those), no
VALIDITY line, the INVALID lines, and `CLOSURE	INVALID	errors=<n>` with n = the number of INVALID lines. A
`hit` line for META-001 is `meta-hit` even if the file has other failures.

Added 2026-11-28 (not implemented; C.14, C.15): check `reclass` (the reclassification registry) and check
`hifdiff` (the HIF differential receipt list).

Added 2026-12-02 (W6-C3; implemented): `reclass` (C.14) and `hifdiff` (C.15); and new checks, each INVALID:
`declare-source` (review §3 15: a `declare` of a bin whose kind, after C.14, its source does not evaluate; lockstep
and model-only files may declare SIM, VARIANT, DIAG and UNREACH bins, rtl-sim files SIM-OUT bins), `held` (C.22),
`manifest`, `pins` and `pin` (C.16), `cases` (C.18), `reviewed` (C.19), `changes` (C.20), `props` (C.21),
`calibration` (C.23). `runset` also fails when two coverage files are equal except for their `run` line, and
`receipts` when two receipt lines are identical (review §3 23). An INVALID report also prints the MANIFEST,
CALIBRATION, HIFDIFF-LIST and PIN lines (C.9).

Tightened 2026-12-02 (W6-C3 round 2; the known gap of round 1, `docs/plans/w6-c3/STATUS.txt`): `runset` compares the
runs, not the bytes. Two coverage files are the same run when they are equal after removing every comment line and the
`run`, `test` and `seed` lines, and after reducing the `stimulus` value to its md5 parts (each `<path>@md5:<hex>`
becomes `md5:<hex>`); such a pair is a `runset` failure, except, in a report with a manifest, two files whose manifest
rows name different sides (C.16: one run per stimulus and side). A copy with another test name, another seed, another
stimulus path or an added comment is still a copy.



Tightened 2026-12-03 (W6-C3 round 4; review L1, H1-H3, M1-M5, L5; ruling W6-64 X1). New check `variants` (C.27, every
report). Checks with new conditions: `manifest` (C.16 round 4: the `rtl=` note, `faults=none`, a `variant-model-only`
line of a bin that C.27 does not close model-only), `pin` (`receipts`, C.1 and C.16 round 4), `cases`, `reviewed`,
`changes` (C.18-C.20 round 4), `receipts` (C.21 round 4), `calibration` (C.23 round 4). L1: an INVALID report prints no
VALIDITY line and no OFFICIAL line. C.9's "After VALIDITY OK" and C.16's "after its VALIDITY line" are about valid
reports, and an INVALID report ends with its CLOSURE INVALID line.


## C.7 Status of each bin (R2)

| kind | status |
|---|---|
| SIM, SIM-OUT, VARIANT, DIAG, UNREACH | no file declares the bin: `OPEN`, cases `0/?`, missing `(no predicate declared)`. Otherwise, with D the declared cases and H the cases with a counted hit: `CLOSED` iff every case of D is in H; else `OPEN`, missing = D minus H |
| FORMAL | `CLOSED-FORMAL` iff a receipt line for the id has `bound unbounded`; else `FORMAL-OPEN` (a bounded proof makes the bin an explicit exclusion reported to the owner, bins:53-56) |
| EXCL | `EXCLUDED`, reason = the bin's `how reached` field copied verbatim |

META-001 is OPEN in every valid report (a hit is `meta-hit`). Added 2026-11-19 (step 2, tightening): it is
shown by its BIN line and `meta=OPEN`; it is not counted in `open=` and has no OPEN line (those cover the SIM,
SIM-OUT, VARIANT and DIAG bins only). If a valid report would show META-001 other than OPEN, the tool stops with
`CLOSURE ERROR` (an internal fault, since `meta-hit` already makes every such input INVALID).

Conditional bins (bins:216-223) are not applied: no owner ruling reaches the tool, so INIT-*, FOL-*, SHD-035,
INIT-026, SHD-030/031 and HIF-025, HIF-040..043 get the status of their frozen kind. The list is printed in
every valid report (CONDITIONAL lines, C.9). Applying a ruling (for example "model only (INIT/FOLLOW not in
RTL)", bins:219-221) is a change of this contract with its own test.

Added 2026-12-02 (W6-C3): FORMAL statuses follow C.21 (a format-1 receipt line never closes a bin); a reclassified
bin (C.14) is FORMAL; a HIF case can also be covered by a valid row of C.15.


## C.8 First counted hit, counted hits

Runs are ordered by run id (byte order). The first counted hit of a bin is, among its counted hit lines, the one
of the first run in that order, and within it the smallest FIRST; printed as `run=R test=T seed=S cycle=C`.
Counted hits = the sum of the COUNT of its counted hit lines.


## C.9 Report layout (R3, R5)

Every line is TAB-separated; the first field is the record type. In this order:

```
COVERAGE-REPORT	protoemu-coverage-report 1
TOOL	sha256=<sha256 of closure_report.py>
BINS	<path>	sha256=<h>	frozen=<FROZEN_BINS_SHA256>	match|MISMATCH	bins=<n>
RECEIPTS	<path>	sha256=<h>	lines=<n>          (or: RECEIPTS	none)
RUNSET	runs=<n>	passing=<p>	failing=<f>
RUN	<run id>	<source>	test=<t>	seed=<s>	verdict=<v>	mismatches=<m|->	compared=<c|->	cycles=<n>	judges=<NAME:V,...|->	herr=<n>	build=<K=V,...|->	model=<m|->	design=<d|->	stimulus=<s|->	passing|failing	file=<path>	sha256=<h>
VALIDITY	OK                                   (or one line per failure:)
INVALID	<check>	<file>:<line>	<detail>
BIN	<id>	<kind>	<status>	<cases>	<counted>	<first>	<receipt>	<reason>	<mark>	uncounted=<n>
...
CLOSURE	COMPLETE	bins=<n>	closed=<n>	closed_formal=<n>	excluded=<n>	meta=OPEN
CLOSURE	INCOMPLETE	open=<n>	formal_open=<n>
OPEN	<id>	<kind>	<cases>	missing=<labels>
FORMAL-OPEN	<id>	<receipts or none>
EXCLUDED	<id>	<reason>
CONDITIONAL	<bins>	<condition>
MODEL-ONLY	<id>	<kind>	<cases>              (or: MODEL-ONLY	none)
SUPPORT	<id>	<kind>	<receipt cell>         (or: SUPPORT	none; added 2026-11-19)
UNCOUNTED	<run id>	<reason>	lines=<n>	count=<n>   (or: UNCOUNTED	none)
COUNTS	<kind>	<status>=<n>	...
CANDIDATE-B ... / CANDIDATE-E ...             (only with --candidates, C.10)
```

BIN columns (R3): `cases` = cases hit / declared (`-` for FORMAL and EXCL); `counted` = counted hits (`-` for
FORMAL and EXCL); `first` = C.8 or `-`; `receipt` = for FORMAL every receipt line as
`<receipt>@<commit>:<bound>:<date>:<method>` joined by ` ; ` (`-` if none or not FORMAL); `reason` = the EXCL
reason (`-` otherwise); `mark` = `RTL` or `model only` for a CLOSED VARIANT bin (`-` otherwise).

Verdict (R5, bins:264-267): `CLOSURE COMPLETE` iff the report is valid, every SIM, SIM-OUT, VARIANT and DIAG bin
is CLOSED, every FORMAL bin is CLOSED-FORMAL, every EXCL bin is listed (EXCLUDED lines) and META-001 is OPEN.
Otherwise, if valid, `CLOSURE INCOMPLETE`, followed by one OPEN line per open bin (bins.tsv order, missing cases
listed; ranges printed as runs `LO..HI` of canonical labels joined by `,`) and one FORMAL-OPEN line per
FORMAL-OPEN bin. An invalid report ends with `CLOSURE	INVALID	errors=<n>`. The EXCLUDED, CONDITIONAL and
MODEL-ONLY lists are printed in every valid report (COMPLETE or INCOMPLETE). MODEL-ONLY lists the CLOSED VARIANT
bins marked `model only`.

CONDITIONAL lines are the bins:216-223 list as written there: `HIF-025,HIF-040..HIF-043`, `INIT-*,FOL-*,SHD-035,
INIT-026` (and every bin that needs an INIT word or FOLLOW_EN = 1), `SHD-030,SHD-031`, `VARIANT` (bins whose
build constants have no RTL build).

UNCOUNTED: one line per run (run-id order) that has at least one uncounted hit line; reason
`failing:<why>[,<why>...]` (`verdict=V`, `mismatches=N`, `compared=0`, `judge=NAME:FAIL`) for a failing run, and
`passing:not-taken` for a passing run whose uncounted lines are only ones its kinds do not take (C.5).

COUNTS: one line per kind in the order SIM, SIM-OUT, VARIANT, DIAG, FORMAL, EXCL, UNREACH: `total=<n>` and then
`CLOSED=<n>	OPEN=<n>` (SIM, SIM-OUT, VARIANT, DIAG, UNREACH), `CLOSED-FORMAL=<n>	FORMAL-OPEN=<n>` (FORMAL) or
`EXCLUDED=<n>` (EXCL).

Internal error: stdout gets only `CLOSURE	ERROR	<exception type>: <message>` (the report is built in memory
and printed at the end), the traceback goes to stderr.

Added 2026-11-19 (step 2; additions and tightenings, no line or field above is removed or changed in meaning):

- RUN lines are in run-id order (byte order, as C.8). Each RUN line has one more field, `stimulus=<s|->`
  (the optional `stimulus` header), right after `design=`; the V2 run set must name stimulus ids (定19).
- `SUPPORT	<id>	<kind>	<receipt cell>` for each receipt line of a non-FORMAL bin (receipt-list order; cell as
  in the BIN `receipt` column), or `SUPPORT	none`; printed in every valid report, after the MODEL-ONLY list and
  before the UNCOUNTED list.
- With `--candidates`, an empty list prints `CANDIDATE-B	none` or `CANDIDATE-E	none`.
- `missing=` of a bin with case list `none` is `-`; of a list bin the missing labels in declared order joined
  by `,`; of a range bin the missing cases as ascending runs: a run of one case is its label, a longer run
  `LO..HI`.
- `first` of a bin without a counted hit is `-`; `counted` of a SIM, SIM-OUT, VARIANT, DIAG or UNREACH bin
  without one is `0`.
- In the CLOSURE ERROR message, TAB, CR and LF are replaced by spaces.

Added 2026-12-02 (W6-C3; C.14-C.23; additions, no line or field above is removed):
- After the RUN lines (so that the first five line types stay COVERAGE-REPORT, TOOL, BINS, RECEIPTS, RUNSET): `MANIFEST<TAB><path><TAB>sha256=<h>` or `MANIFEST<TAB>none`; `CALIBRATION<TAB><receipt>:<line><TAB>
  match` or `CALIBRATION<TAB>none`; `HIFDIFF-LIST<TAB><path><TAB>sha256=<h><TAB>lines=<n>` or `HIFDIFF-LIST<TAB>none`;
  then one `PIN` line per pinned file read (C.16). These lines are printed in INVALID reports too.
- After VALIDITY OK: `OFFICIAL<TAB>yes` or `OFFICIAL<TAB>no<TAB><reasons>` (C.16).
- BIN: a reclassified bin shows kind `FORMAL` and mark `reclass:<from>`; a SIM-OUT bin closed with a HIF row the mark
  `hifdiff`; the `receipt` cell of a format-2 line is `<receipt>@<commit>:<bound>:<date>:<method>:<property>:rtl=<rtl>`.
- After the CONDITIONAL lines: one `RECLASS` line per registry row (C.14). After the SUPPORT lines (with
  `--hifdiff`): one `HIFDIFF<TAB><id><TAB><case><TAB><stimulus><TAB><raw>:<same_line>` per valid row, or `HIFDIFF<TAB>none`.
- UNCOUNTED reasons: `failing:` also `design=model-adapter` (C.16) and `judge=<NAME>:missing` (C.17); a passing run
  prints `passing:<why>[,<why>]`, whys `not-taken`, `unreviewed`, `superseded` (C.19) in that order.
- COUNTS count bins by their kind after C.14.

Added 2026-12-02 (W6-C3 round 2, C.16): the passing reason `side-failing` (a lockstep hit whose stimulus has a failing
run on the other side, official reports); the order of the passing reasons is `not-taken`, `side-failing`,
`unreviewed`, `superseded`.



Tightened 2026-12-03 (W6-C3 round 4; review M3, M6, L1, H3, M2).
- The passing reasons, in this order: `not-taken`, `side-failing`, `unreviewed`, `superseded`, `disagreed`.
  `disagreed` (C.19 round 4) marks a bin whose last reviewed.tsv row of the current hashes says DISAGREE.
- PIN lines also for `variants` (C.27, every report) and `receipts` (C.16 round 4, an official report with that pin).
- L1: OFFICIAL follows VALIDITY OK; an INVALID report has neither (C.6 round 4).
- M6, what `CLOSURE COMPLETE` states: the report is valid and official (C.16, with the calibration of C.23), and every
  SIM, SIM-OUT, VARIANT and DIAG bin has counted hits of every declared case (C.5, C.7), every FORMAL bin its receipts
  (C.21), in this report's run set. It does not state that every run of the plan was run, nor that every run passed:
  a run the runner left out of the manifest leaves no trace, and a failing run that is in it is only an UNCOUNTED
  line. Limit: the pre-registered run list of 定19, pinned by the manifest with one row per stimulus and side
  required, and a `failing=<n>` field on the CLOSURE line, belong to the W7 run-set runner (C.25 round 4).


## C.10 R6 candidate lists (`--candidates`)

Only for a valid report. The seeded choice itself is not made here (定19: v1 §6.2 seed, sub-seeds by a committed
rule; role 丁 calibrates).

- `CANDIDATE-B<TAB><id><TAB><run id>` for every CLOSED bin (bins.tsv order) whose counted hits all come from one
  run: removing that run turns the bin OPEN (R6 (b)).
- `CANDIDATE-E<TAB><id><TAB><CASES><TAB>cases=<n>` for every CLOSED bin whose `how reached` starts with `Sweep:`
  and that declares n >= 2 cases; case i (0-based) is the i-th label of the declared order (list order; range
  ascending) (R6 (e)).


## C.11 Exit status

| rc | meaning |
|---|---|
| 0 | `CLOSURE COMPLETE` |
| 1 | `CLOSURE INCOMPLETE` |
| 2 | usage error (argparse); no CLOSURE line |
| 3 | `CLOSURE INVALID` |
| 4 | `CLOSURE ERROR` (internal error of the tool; a traceback goes to stderr) |

Read the CLOSURE line; the rc only repeats it.

Added 2026-12-02 (W6-C3, C.16): rc 0 needs `CLOSURE COMPLETE`, which needs `OFFICIAL yes`.



Tightened 2026-12-03 (W6-C3 round 4; review M7). The table above is the rc of a report. `--list-refs` (C.26) is not a
report: rc 0 every listed file present, 1 one missing, 2 usage error, and no CLOSURE line; read its REFS line. A
caller must not read a `--list-refs` rc as a verdict. The codes are kept this round (C.1 round 4).


## C.12 Tests

```
PYTHONDONTWRITEBYTECODE=1 tools/hostguard/hostguard.sh python3 -m unittest -v tools/coverage/tests/test_closure_report.py
```

The tests run the tool as a subprocess on the real `model/bins.tsv` and on coverage files they write to a
temporary directory. Verdict: unittest's last line (`OK` or `FAILED (...)`). The first test checks that every
non-complete outcome gives a non-zero rc (W4 plan §4 通则).

Added 2026-11-19 (step 3): red first, on a stated stub (fixed `CLOSURE COMPLETE`, rc 0), then green on the tool;
the author's own mutant check of the tests is `docs/plans/w4-n/mutants.sh` (summary line `MUTANTS RESULT`). Runs,
hashes and raw output: `docs/plans/w4-n/local-runs.txt`. Neither is the R6 calibration (C.13).



Added 2026-12-03 (W6-C3 round 4): the tests of rounds 1-4 are `tools/coverage/tests/test_closure_report.py`,
`test_tighten.py`, `test_round2.py`, `test_rawform.py`, `test_round3.py`, `test_listrefs.py`, `test_round4.py` (fixture
forms in `r3forms.py` and `r4forms.py`); outside this directory `docs/plans/w4-runset/test_binstatus.py`,
`test_covmanifest.py` and `docs/plans/w6-c3/test_checktables.py`. The stated bad tools for the round-4 tests that the
round-3 tool passes: `docs/plans/w6-c3/r4bad.py` (summary line `R4BAD RESULT`).


## C.13 Limits and open points

- R6 calibration is not done by this package: (a) the injected META-001 half, (c) and (d) by role 丁 with bad
  examples; (b) and (e) need the seed drawn with the mutation sample (定15) and wait. Until R6 is red first and
  then green, no report of this tool is an official closure report (bins:268).
- BEG-040: design v1:531 voids the frozen bin under rule (a) (its text contradicts (a)); `model/bins.tsv` is
  unchanged, so the tool reports it as the SIM bin it is; with a correct predicate it stays OPEN until the bin
  is changed through R7. Added 2026-11-28: changed through R7 (C.2, "Changed 2026-11-28"); its text now states
  rule (a). Added 2026-11-29: four frozen bin texts restate a rule that batch W4-2 made precise and were not changed, because R7 was not invoked for them; none has a predicate (each OPEN 0/? in `docs/plans/w4-runset/binstatus.tsv`). FOL-003 says "ACCEPT err = 0 changes nothing", while such an ACCEPT keeps ACC* (case 5 of isa 7.3.1; C.2) but still blocks a same-cycle re-phase (design v1 S62). PKTX-001 says "OE <- 1 on both pins" without the DIFF = 0 case (only VP_A, isa 6.2.3). BEG-037 and PKRX-069 name VIS[VP_B], which isa 6.11 now compares through INSEL as held in d (S64 (c)). They go to the next R7 ruling, before a predicate for them is written. Added 2026-12-01: the owner's R7 ruling of 2026-12-01 rewrote the four texts to these readings and made SHIFT-015 and BEG-040 case lists (C.2, "Changed 2026-12-01").
- WAIT-004: the predicate checks T only (b11_wait.ml:107); its CLOSED does not count under the 2026-11-28 text until PS is added, red first and re-reviewed.
- Long-count bins T-011, LONG-010, LAT-022 (定14) and any later bin change alter bins.tsv: new frozen hash
  (C.2). Added 2026-11-28: owner ruling on batch W4-2. The long-count bins do not alter bins.tsv: they go back
  to FORMAL through the reclassification registry (C.14), which the tool does not read yet.
- Added 2026-11-28: HIF bins closed by the W4-I differential (C.15) are not implemented; the receipt list is
  built and blind-checked in W6.
- Conditional rulings are printed, not applied (C.7).
- Added 2026-11-19 (step 4): no real V2 run exists yet. A synthetic run set on the real bin list,
  `docs/plans/w4-n/synthetic/synthetic.py` (`make`, `check`, `all`; summary line `SYNTHETIC RESULT`), shows
  every R2 status and both R5 verdicts; its case lists are placeholders, not the bins' case lists, and it is not
  R6 calibration. Its reports: `docs/plans/w4-n/raw/synthetic/`.
- Added 2026-11-21 (role 乙, `docs/plans/w4-run038/`): bin RUN-038 ("Two lockstep runs, states compared by script")
  is decided by the two-run check of `tools/coverage/pred/README.md` P.7. On a HIT it writes a pair file, an ordinary
  C.3 `source lockstep` file of the run set with one `hit RUN-038 - cmp 1 <N-1>` line; this tool reads it like any
  other file and is unchanged.
- Added 2026-12-02 (W6-C3; review §3 9, 19, 20-22, 24, 25): (a) R6 (f), META-001 fires: the evaluator of META-001 fed,
  for n = 0, 1, 2, a view whose export after the step holds `core<n>.ISR_CNT = 17` must report the hit in that row; it
  is a predicate-side receipt (the batch that owns META-001), repeated when that predicate changes; this tool reads no
  such receipt. (b) Reachability: the reclassified bins (C.14) close with the receipts of C.21 (proof list W7-W8);
  SIM-OUT, HIF and REC need rtl-sim files (W7-W8; C.16 refuses rtl-sim rows until their raw form is fixed); the
  shadow and LEARN bins need runs on an RTL with the shadow unit (W6-B1, W6-B2, W6-C4); VARIANT bins need an RTL build
  with their constants or a `variant-model-only` line (C.16); a bounded FORMAL bin needs an owner R7 ruling. A class
  without a path keeps the verdict INCOMPLETE. (c) Not changed, noted: `cycle` in C.3, C.8 and C.9 is the row index K
  of H.8.3, not the model's counter c (review §3 20); the window end TO is the first row of the next chip-reset block
  whose model outputs are valid (H.8.3; review §3 21); `compared` plus the uncompared rows inside `herr` windows is not
  checked against `cycles`, because no file carries the number of compared rows inside windows (review §3 22); the
  conditional set and the CFG-040 reopen condition stay as printed text (review §3 24); R6 (b) and (c) keep their
  wording (review §3 25).



Superseded notes 2026-12-03 (W6-C3 round 4; review L2, H1, H3, M5). Each names the later text that replaces a bullet
above; the bullets stay as written.
- "R6 calibration is not done by this package ...; (b) and (e) need the seed ... and wait": superseded by C.23
  (2026-12-02, rounds 3 and 4). R6 (a)-(e) run on the build machine on run r2's run set, with the seeded choices of (b)
  and (e) (`docs/plans/w6-c3/r6/r6.py`), and a report is official only with a calibration row of its own tool (C.16,
  C.23). R6 (f) stays a predicate-side receipt this tool does not read (limit, C.25 round 4).
- "WAIT-004: the predicate checks T only": superseded, measured 2026-12-03. The predicate checks T and PS since
  86162e3f (W6-D1, 2026-12-01; `tools/coverage/pred/b11_wait.ml` `w004 = w004x ~regs:[ "T"; "PS" ]`, plant
  `wait004-ps-unchecked`), red first in 7c1a0c1b, and was reviewed AGREE at `docs/plans/w6-d1-review/review.md:130`.
  WAIT-004 is not held (C.22 round 4). Its hits count as any bin's do, through C.18-C.20, whose rows now name the bin
  text they judged (round 4).
- "... which the tool does not read yet" (the long-count bins) and "HIF bins closed by the W4-I differential (C.15) are
  not implemented": superseded by C.6 "Added 2026-12-02 (W6-C3; implemented)": the tool reads the registry (C.14) and,
  with `--hifdiff`, the HIF list (C.15).
- "no real V2 run exists yet": superseded. Real run sets exist: run r2 of `docs/plans/w4-runset/` (the run set of R6,
  C.23) and the RUNSET part of `docs/plans/w6-c4/job2.sh` (ruling W6-65). The synthetic set stays a test of the tool
  and is not R6.
- (b) "VARIANT bins need an RTL build with their constants or a `variant-model-only` line (C.16)": superseded by C.27.
  A VARIANT bin closes only as `tools/coverage/variants.tsv` says: from a file whose build has the bin's constants,
  lockstep files for `rtl` rows, model-only files with a `variant-model-only` line for `model-only` rows, and never in
  an official report for `none` rows.


## C.14 Reclassification registry (added 2026-11-28; the tool does not read it yet)

Superseded 2026-12-03 (W6-C3 round 4, review L2): "the tool does not read it yet" in the heading is superseded by C.6
"Added 2026-12-02 (W6-C3; implemented)": the tool reads the registry since W6-C3. The heading stays as written.


Owner ruling 2026-11-28 (ruling 93 (6) on batch W4-2, `docs/plans/2026-11-22-s13-batch-w4-2.md` section 7, row
"长计数 bin"; design v1 §13 change record S68): the long-count bins T-011, LONG-010 and LAT-022 go back to FORMAL.
This follows the rule frozen with the bin list (design v1:472 "跑不动的改回形式化并报告"; isa App. B row 367;
bins:188-193; the bins.txt addition at bins:287-311). Ruling 62 in `docs/plans/2026-11-19-w4-progress.md`
(2026-11-22) found the lockstep runs impractical: about 26.7 days for 2^31 cycles and 53.5 days for 2^32 cycles.
`model/bins.tsv` is not changed for this: the three lines keep kind SIM, and the frozen hash (C.2) does not change. The change is kept in a separate registry, which the tool will
read:

- Path: `DIR/model/bins-reclass.tsv`, fixed, with no option. Its sha256 at creation is
  `8f1d721a823186edfd7583ab2853da2d32e6a22a714305c4a57b28585eaee85a`. With the tool change it becomes a constant in
  `closure_report.py`, as the C.2 hash is. A later change of the file is a change of that constant and needs an
  owner ruling (R7).
- Format, as C.2 and C.4 "Added":
  - bytes TAB, LF or 0x20-0x7E only;
  - the last line ends with LF;
  - no empty line and no comment line;
  - line 1 exactly `id<TAB>from<TAB>to<TAB>ruling<TAB>reason`;
  - then one line per bin, with 5 non-empty fields.

| field | content |
|---|---|
| `id` | a bins.tsv id |
| `from` | the bin's kind in bins.tsv |
| `to` | the kind the report uses |
| `ruling` | the owner ruling that admits the row: its date (`YYYY-MM-DD`) and where it is recorded |
| `reason` | free text without TAB: why, and which receipt is to close the bin |

A row is invalid when any of the following holds. An invalid row makes the report INVALID (C.6 check `reclass`).
- The file breaks the format above, or cannot be read, or its sha256 differs from the pinned one.
- The id is not in bins.tsv.
- The id occurs on two rows.
- `from` is not the bin's kind in bins.tsv.
- `to` is not `FORMAL`.
- The bin is not one this ruling admits. The ruling admits a bin of kind SIM whose how-reached field cites
  B row 367, which is exactly T-011, LONG-010 and LAT-022. META-001 and every other bin need a new owner ruling
  and a change of this section.
- `ruling` contains no date in the form `YYYY-MM-DD`.
A missing file counts as a file that cannot be read (first item): the report is INVALID, so the ruling cannot drop out unnoticed. (Changed 2026-11-29 after the independent checks of the batch; the first text made a missing file no error, which neither the batch nor the ruling says.)

What changes once the tool reads the registry:
- Every part of the report treats the bin as kind `to`: C.5 (its hits are uncounted), C.7 (CLOSED-FORMAL only with
  an unbounded receipt line, C.4) and R5.
- Its BIN line shows the kind `FORMAL` with a mark naming the frozen kind. Every valid report prints one line per
  row. The layout of both is fixed with the tool change (C.9).
- The receipts that are to close the bins:
  - T-011: the P1 timeout-path proof (isa 3.15.1 item 1).
  - LONG-010 and LAT-022: proofs of the boundary 32-bit counter wrap and of the latch cycle field across it. These
    are on no proof list yet and go on the W6 proof list (ruling 62).
- No long simulation is run as side evidence (batch W4-2 section 7).

Until then the tool is unchanged:
- The three bins get their frozen kind SIM, so they are OPEN unless hit.
- Reports for the owner list them as "FORMAL by ruling, FORMAL-OPEN".
- The tool change comes in W6, with tests that are red first and with bad examples from someone who has not seen
  the implementation.


Changed 2026-12-02 (W6-C3, `docs/plans/w6-c3/README.md` row C.14; review §3 13). The tool reads the registry at
`DIR/model/bins-reclass.tsv`; its sha256 is the constant `RECLASS_SHA256` (8f1d721a..., the hash at creation above).
"Until then" no longer holds: the three bins are FORMAL in every part of the report (C.5, C.7, R5, C.6
`declare-source`), their BIN line shows kind `FORMAL` and the mark `reclass:SIM`, every valid report prints one line
`RECLASS<TAB><id><TAB><from><TAB><to><TAB><ruling>` per row, and FORMAL-OPEN is the tool's own status, so a report
for the owner restates no status (the interim wording "FORMAL by ruling, FORMAL-OPEN" is withdrawn). The properties
that close them are rows of `tools/coverage/props.tsv` (C.21).

## C.15 HIF bins closed by the W4-I differential (added 2026-11-28; the tool does not read it yet)

Superseded 2026-12-03 (W6-C3 round 4, review L2): "the tool does not read it yet" in the heading is superseded by C.6
"Added 2026-12-02 (W6-C3; implemented)": the tool reads the list given with `--hifdiff` since W6-C3. The heading stays
as written.


Owner ruling 2026-11-28 (ruling 93 (4) in `docs/plans/2026-11-19-w4-progress.md`; W5 report
`docs/plans/2026-11-22-w5-report-draft.md` §2 item 4; design v1 §13 change record S69): a declared case of a HIF bin
can also be closed by the W4-I cycle-by-cycle differential. The HIF bins are area HIF, kind SIM-OUT, 45 bins. The
differential compares the host_if RTL with the host_if reference model (`docs/plans/w4-i/diff/README.md`; for
example set `all` on hw 0931d91, 22/22 SAME, `docs/plans/w4-i/diff/raw/a1-20261121234930.txt`). The owner agreed to
change the approved closure rule for this point only. Only the cases that the differential actually covers are
closed, each mapped one by one in a receipt list that the tool reads, like C.4.

- Option `--hifdiff PATH`, added to C.1 with the tool change. Without it, no case is closed this way.
- Format, as C.4 "Added": line 1 exactly
  `id<TAB>case<TAB>stimulus<TAB>raw<TAB>same_line<TAB>cover_line<TAB>hw<TAB>ref`, then one line per mapping with 8
  non-empty fields.

| field | content |
|---|---|
| `id` | a bins.tsv id of area HIF and kind SIM-OUT |
| `case` | one label of the bin's declared case list (`-` for a bin declared `none`, C.3) |
| `stimulus` | the differential's stimulus name (`hifdiff.exe list`) |
| `raw` | path, relative to `--root`, of the raw output of a differential run |
| `same_line` | int: the line number in `raw` of that stimulus's SAME result (`HIFDIFF-SET STIM <stimulus> SAME ...` or `HIFDIFF RESULT <stimulus> SAME ...`) |
| `cover_line` | int: the line number in `raw` of a cover line of that stimulus alone, showing that the case is reached |
| `hw` | the RTL commit of the run in `raw` (7-40 lower-case hex digits) |
| `ref` | the host_if reference-model commit of that run (7-40 lower-case hex digits) |

A bin may have several lines, and a case may have several lines (different stimuli).

A row is invalid when any of the following holds. An invalid row makes the report INVALID (C.6 check `hifdiff`).
- The list breaks the format above.
- The id is not in bins.tsv, or is not of area HIF and kind SIM-OUT.
- No coverage file of the run set declares the bin, or the case is not in its declared list. The list never defines
  cases: they come from the bin's predicate (bins:60-66, C.3).
- A line occurs twice.
- `raw` is not a regular file under `--root`.
- Line `same_line` of `raw` is not a SAME result line for `stimulus`, or `raw` has a DIFF, INVALID or ERROR result
  for that stimulus.
- Line `cover_line` of `raw` is not a cover line of that stimulus alone. The union line `HIFDIFF-SET COVER` of a set
  run does not count. The W4-I raws print only union lines for sets, so a row needs one of two things: the
  `HIFDIFF COVER` line of a run of that stimulus alone (`hifdiff.exe run`), or a per-stimulus cover line added to
  the set output by a change of the W4-I package.
- `hw` differs from the RTL commit of the run set that the report closes. That is the commit named by the `design`
  key of the rtl-sim files. If `design` carries a design id, how the tool ties the two is fixed with the tool
  change.
- `hw` or `ref` is not 7-40 lower-case hex digits.
The tool cannot judge whether the cover line really shows that case. The blind check below does that.

What changes once the tool reads the list:
- For a bin in the list, a declared case is covered when it has a counted hit (C.5) or a valid row.
- C.7's CLOSED then holds when every declared case is covered. The bin is marked `hifdiff` when some case is covered
  only by a row, and the rows are printed. The layout is fixed with the tool change (C.9).
- A failing differential never closes anything, because its result line is not SAME.
- C.5 and C.7 are unchanged for every bin and case that the list does not map.

The list is built in W6, and someone who did not build it checks it blind, row by row against the raw: does the
stimulus reach that case? The tool change comes with tests that are red first and with bad examples from someone
who has not seen the implementation. Until then the tool reads no such list, and the HIF bins get the status of
their frozen kind (C.7).

Open point (added 2026-11-29 after the independent checks of batch W4-2; for the independent review of ruling
93 (7), then the owner). As written, no row can be valid before two things exist that do not exist now. First,
no coverage file declares a HIF bin's case list: no HIF bin has a predicate (all 45 are "predicate none" in
`docs/plans/w4-runset/binstatus.tsv`). Second, the `hw` check names the `design` key of the run set's rtl-sim
files, and rtl-sim runs come with the cocotb host in W7-W8. Who writes the HIF declarations in W6, so that the
list still defines no case, and which commit `hw` is compared with in a run set without rtl-sim files (for
example the `design` key of its lockstep files, C.3), are not fixed. Until both are fixed, this path closes
nothing.

Changed 2026-12-02 (W6-C3, `docs/plans/w6-c3/README.md` rows 14 and C.15; review §3 14; plan W定8: HIF closes only
from W7-W8). The tool reads the list given with `--hifdiff PATH`. The format has two more columns: line 1 exactly
`id<TAB>case<TAB>stimulus<TAB>raw<TAB>same_line<TAB>cover_line<TAB>hw<TAB>ref<TAB>raw_sha256<TAB>check`, 10
non-empty fields. Besides the invalid rows listed above, a row is invalid (check `hifdiff`) when: `hw` or `ref` is
not 40 lower-case hex; `raw_sha256` is not the raw file's sha256; the raw file's first comment line that names a
`hw commit <40 hex>` names another commit than `hw`, or names none; its first comment line that names a `hif-ref commit
<40 hex>` names another commit than `ref`, or names none; `check` (`<path>:<line>`, the blind check's row) does not
exist or does not name the id, the case and `AGREE`; no **rtl-sim** file of the run set declares the bin (a lockstep or
model-only file may not declare a SIM-OUT bin at all, C.6 `declare-source`); line `cover_line` does not start with
`HIFDIFF COVER `, or the first line after it that starts with `HIFDIFF RESULT ` does not name `stimulus`, or a
`HIFDIFF COVER ` line lies between them (the union line `HIFDIFF-SET COVER` never counts). This answers the open point
above: the declarations come only from rtl-sim files (W7-W8); `hw` is compared with the raw file's own header and, in
an official report, with the manifest's `rtl` (C.16 `pins`); before W7-W8 no row is valid, so the list closes nothing.
In an official report the list must be the file of the manifest's `pin hifdiff` line. A valid row covers its case;
a bin some of whose cases are covered only by rows has the BIN mark `hifdiff`, and every valid row is printed (C.9).


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3), D1, D2). The manifest's `pin hifdiff`
line names the fixed path `tools/coverage/hifdiff.tsv` (C.16 round 3), and `raw` and `check` follow C.4's path rule
(round 3). The `check` record is not pinned by a sha256 (C.18-C.20 pin theirs since round 3): it stays held with the
HIF rows (C.25); a change of the check file after the list was written is not detected until C.15 is tightened.

## C.16 Official mode and the run-set manifest (added 2026-12-02, W6-C3; review §3 1, 2, 7, 10, 12)

Tightened 2026-12-02 (W6-C3, `docs/plans/w6-c3/README.md`; plan W定8). The values that decide closure were typed by
the producers and compared with nothing pinned (review section 2 (4)). A report is now *official* only when it is
made with `--manifest PATH` and the tool is calibrated (C.23). Every report prints `OFFICIAL<TAB>yes` or
`OFFICIAL<TAB>no<TAB><reason>[,<reason>]` (reasons `no-manifest`, `calibration=none`) after its VALIDITY line.
`CLOSURE COMPLETE` needs `OFFICIAL yes`: a valid report that would be COMPLETE and is not official prints
`CLOSURE<TAB>INCOMPLETE<TAB>open=0<TAB>formal_open=0` (rc 1). Only an official report's statuses are closure
statuses; a non-official report is a progress view (the run-set runner, binstatus.py and the predicate jobs read
such reports; nothing they quote is a closure status).

Option `--manifest PATH` (C.1). The manifest is written by the run set's runner after the runs and committed with
the run set's records; the report prints `MANIFEST<TAB><path><TAB>sha256=<h>` (or `MANIFEST<TAB>none`) after the RUN
lines (C.9). Format: bytes TAB, LF or 0x20-0x7E only, the last line ends with LF, no empty line, no comment line;
line 1 exactly `protoemu-coverage-manifest 1`; then header lines, then `run` lines (a header line after a `run` line
is an error).

| line | fields | rule |
|---|---|---|
| `model` | 40 lower-case hex | once: the model commit of every lockstep and model-only run |
| `rtl` | 40 lower-case hex | once: the RTL commit of every lockstep run, of every format-2 receipt (C.4) and HIF row (C.15) |
| `sides` | `S[,S...]` | once: the RTL sides admitted as V2 sides, each `cyclesim` or `verilator`, none twice (`model` is never a V2 side; which sides are V2 sides is the owner's, design v1 §6.3) |
| `build` | NAME, VALUE | exactly seven, the RTL build: FIFO_DEPTH, PKT_HW, LATCH_PRESENT, SHD_PRESENT, INIT_RTL, FOLLOW_RTL, REC_DEPTH_LOG2 (H.8.3), each once, VALUE an int |
| `pin` | NAME, PATH, SHA256 | NAME `cases`, `reviewed`, `changes` once each (required), `hifdiff` at most once; PATH relative to `--root`; SHA256 64 lower-case hex |
| `variant-model-only` | ID | repeatable: a VARIANT bin whose build constants have no RTL build (bins:46-50); no ID twice |
| `run` | ID, SOURCE, COV, COV_SHA256, RAW, RAW_SHA256, RESULT_LINE, MD5, SIDE | one per run: run id; `lockstep`, `model-only` or `rtl-sim`; the coverage file and the raw output (stdout of the run) relative to `--root` with their sha256; the line number of the RESULT line in RAW; the stimulus md5 (32 lower-case hex); SIDE `cyclesim` or `verilator` for lockstep, `-` for model-only |

Check `manifest` (C.6). Each of these is INVALID:
- the format above is broken, or the file cannot be read (`read`);
- a coverage file of the run set without a `run` line of its run id, or whose line's COV is not that file, or a
  `run` line whose coverage file is not in the run set; two `run` lines with one id;
- SOURCE differs from the file's `source`; COV_SHA256 or RAW_SHA256 differs from the file's sha256; RAW is not a
  regular file under `--root`;
- an `rtl-sim` row: the raw form of rtl-sim runs (judge classes, host-error writes, RESULT line; review §3 10, 11)
  is fixed with the cocotb host (W7-W8); until then no rtl-sim run is part of an official report;
- line RESULT_LINE of RAW is not the only line of RAW that starts with `RESULT `, or is not of its source's form,
  or disagrees with the file's `verdict`. Lockstep (H.7): `RESULT 0 mismatches (` and `RESULT MODEL-ONLY from ` go
  with `verdict PASS`, `RESULT MISMATCH` with FAIL, `RESULT ERROR` with ERROR, `RESULT INVALID` with INVALID; any
  other line (a scope run's `RESULT scope=` included) is not a lockstep RESULT line. Model-only (the K2 runner,
  `docs/plans/w6-c3/README.md` section 3): `RESULT PASS (<n> rows)` with PASS, `RESULT ERROR: ` with ERROR;
- RAW has not exactly one header line before RESULT_LINE (lockstep: `LOCKSTEP ` ... H.7; model-only:
  `MODEL-ONLY-RUN `), or its `md5=` is not MD5, or (lockstep) its `rtl=` is not SIDE, or SIDE is not in `sides`;
- the file has no `stimulus` line, or its value does not end with `md5:<MD5>` (the H.8.6 default form
  `STIM@md5:<hex>`).

Check `pins` (C.6; review §3 7, 12). Each of these is INVALID in an official report:
- a lockstep or model-only file whose `model` is not the manifest's `model`;
- a lockstep file whose `design` is neither `hw@<rtl>` nor `<rtl>` (`rtl` of the manifest);
- a lockstep file whose seven `build` lines are not the manifest's RTL build;
- a format-2 receipt line (C.4) whose `rtl` is not the manifest's `rtl`; a HIF row (C.15) whose `hw` is not it.

Counting in an official report (C.5, review §3 12): SIM and VARIANT hits come only from files of the RTL build (by
`pins`). A VARIANT bin takes model-only hits only if the manifest lists it `variant-model-only`; otherwise its
model-only hits are not taken (`passing:not-taken`) and it closes only with the mark `RTL`.

Pinned tables (C.18-C.20, C.15): each `pin` line's file must exist and have that sha256, else INVALID `pin`. The
report prints `PIN<TAB><name><TAB><path><TAB>sha256=<h><TAB>match|MISMATCH` for every pinned file it read (the
manifest's and the constant ones, C.14, C.21, C.22).

In every report, official or not (review §3 1): a lockstep file whose `design` is `model-adapter` (H.8.6, `--rtl
model`) is failing, UNCOUNTED reason `design=model-adapter`. The harness's refusal of `--coverage` under `--rtl model`
(review §3 1, H.8.6 refusal 3b) is the harness's change, not this tool's.

Tightened 2026-12-02 (W6-C3 round 2, `docs/plans/w6-c3/README.md` section 7; ruling W6-42 (4) and (5)). Each item is
INVALID `manifest` unless stated otherwise:
- `sides` names both sides, `cyclesim` and `verilator`, each once (any order): V2 is the generated Verilog on
  Verilator (design v1:226), and the Cyclesim side is run as before. A manifest with one side is INVALID.
- Every stimulus of a lockstep run row (its MD5) has exactly one run row on each side; every pair row (below) has
  exactly one pair row of the same two stimuli on each side. A stimulus run on one side only is INVALID.
- Two rows with the same RAW_SHA256; two run rows with the same MD5 and SIDE; two pair rows with the same two
  stimuli and SIDE.
- Pair rows (the RUN-038 pair file, `tools/coverage/pred/README.md` P.7.3): a lockstep row whose line RESULT_LINE of
  RAW starts with `RUN038 RESULT `. That line is the only line of RAW that starts so, it is `RUN038 RESULT HIT` (the
  pair file is written only on HIT) and the file says `verdict PASS`; RAW has exactly one `RUN038 INPUT A ` and one
  `RUN038 INPUT B ` line before it, each with `run=<id>` and `md5=<hex>`; each names a lockstep run row of the
  manifest (not a pair row) with that MD5 and the pair row's SIDE; the pair row's MD5 is B's. The other RAW rules
  (one `RESULT ` line, one `LOCKSTEP ` line) apply to the other lockstep rows only.
- Counting (C.5, official reports): a hit of a lockstep run counts only if every run row of its stimulus (one per
  side) is passing; otherwise it is uncounted with the passing reason `side-failing` (C.9). A V2 failure on one
  side is never hidden by a pass on the other.
- `pred` lines (C.3, H.8.3): in an official report every lockstep and model-only file except a pair file has
  `pred` lines that name exactly the `.ml` and `.mli` files directly in `--root`/`tools/coverage/pred/`, each with
  that file's sha256; otherwise INVALID `pins`. The run set was made with the predicates of the tree the report reads
  (C.19 admits them against that tree).
- The run-set runner writes one manifest part per side (`sides` with its one side); the official manifest is the
  merge of the two parts (`docs/plans/w4-runset/covmanifest.py merge`), with every coverage file and raw output kept
  under `--root`.


Corrected 2026-12-02 (W6-C3 round 2; C.16 raw binding, "exactly one header line" and "its `rtl=` is not SIDE").
Measured in the build-machine run `docs/plans/w6-c3/raw/r2job-20261202102129.txt`: lockstep.exe's own raw output has
the H.7 header line `LOCKSTEP run=<id> stim=<path> md5=<hex> rtl=cyclesim(standin good) seed=1 build=... rows=...`
followed by `LOCKSTEP source ...` lines (the stimulus's source comments), so the rule as written refused every real
lockstep raw output (the manifest writer: "5 LOCKSTEP lines before the RESULT line, not 1"). The rule means: the
header is the one line before RESULT_LINE that starts with `LOCKSTEP run=` (two such lines: refused); its `md5=` is
MD5; SIDE is compared with the side word of its `rtl=` value, which lockstep.exe writes as `rtl=<side>` or
`rtl=<side>(<note>)` (`tools/lockstep/bin/lockstep.ml` side_note: `(standin S[, core-variant V][, boundary-variant
B])` on Cyclesim, `(design D, x-initial zero|seed N)` on Verilator); a value whose note has no closing `)` is no
side. Still refused: two header lines, another side word (`cyclesim-g1` is not `cyclesim`), swapped sides, another
md5. This states which line and which part the text meant; it is for the independent review to confirm (C.24).
Tests: `tools/coverage/tests/test_rawform.py`, red first (`docs/plans/w6-c3/raw/local/rawform-red-*.txt`).


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3); D1, D2, G1). These are INVALID (check `manifest`
unless named):

- D1: a COV or RAW that breaks C.4's path rule (round 3).
- D2 (check `pin`): a `pin` line whose PATH is not, as written, the fixed path of its table: `cases`
  `tools/coverage/cases.tsv`, `reviewed` `tools/coverage/reviewed.tsv`, `changes` `tools/coverage/changes.tsv`,
  `hifdiff` `tools/coverage/hifdiff.tsv` (`./tools/coverage/cases.tsv` is not it); the table is then not read. The
  other tables have fixed paths and no pin line: `model/bins-reclass.tsv` (C.14), `tools/coverage/props.tsv` (C.21)
  and `tools/coverage/held.tsv` (C.22) are hash-pinned by constants of the tool, `tools/coverage/calibration.tsv`
  (C.23) is checked row by row; a `pin` line of any other NAME is INVALID (NAME list above). Until round 3 a pin line
  could name a copy of a table anywhere under `--root` (role 丁's T07).
- G1, a lockstep row (not a pair row): RAW has exactly one H.7 `COUNTS ` line before RESULT_LINE with int
  `compared_cycles`, `model_only_cycles` and `mismatch_cycles`; the file's `cycles` is the header's `rows=`, its
  `compared` is `compared_cycles`, its `mismatches` is `mismatch_cycles`; `compared_cycles + model_only_cycles` is at
  most `rows=`. The raw output agrees with itself: `RESULT 0 mismatches (N cycles, ...)` needs N = compared_cycles and
  mismatch_cycles = model_only_cycles = 0; `RESULT MODEL-ONLY from ...; N cycles compared, M model-only` needs N =
  compared_cycles, M = model_only_cycles >= 1 and mismatch_cycles = 0; `RESULT MISMATCH (first at row K, cycle c; X
  mismatching cycles of N compared)` needs X = mismatch_cycles >= 1 and N = compared_cycles; a passing RESULT line
  (H.7 table: `0 mismatches`, `MODEL-ONLY`) with a `FIRST-MISMATCH ` or `MISMATCH row=` line before it is INVALID.
- G1, a model-only row: the file's `cycles` is the `MODEL-ONLY-RUN` line's `rows=`, and `RESULT PASS (N rows)` has
  N = rows=.
- G1, a pair row: RAW has exactly one `RUN038 COUNTS rows=N` line before RESULT_LINE, and the pair file's `cycles`
  and `compared` are N and its `mismatches` 0; each of the five premises of P.7.3 (`passing`, `same-build`,
  `same-ops`, `v-differ`, `halted`) has exactly one `RUN038 PREMISE <name> OK` line and no other premise name
  occurs; each `RUN038 INPUT A|B` line says `rows=N verdict=PASS mismatches=0 compared=N`, and its rows, verdict,
  mismatches and compared are the `cycles`, `verdict`, `mismatches` and `compared` of the file of the run row it
  names.

What still passes (G1's limit): the tool binds the file to the raw output and the raw output to itself; it cannot
tell a raw output that was edited consistently (COUNTS, RESULT, mismatch block, rows=) together with its file and the
manifest's two sha256 values from a real one. Its defence is outside the tool: the raw outputs are committed as the
run set's records (C.16 above) and are the copies the build machine printed (bm-runs.txt lines of the run). Until
round 3 a failing run whose file and RESULT line were both edited to PASS, its COUNTS line still saying
`mismatch_cycles=2`, was official and valid (role 丁's R02).

`docs/plans/w4-runset/covmanifest.py merge` (round 3) refuses a part whose run line has a COV or RAW breaking C.4's
path rule, or whose pin line names another path than the fixed one.


Tightened 2026-12-03 (W6-C3 round 4; review M1, M2, H3, L4, L6, M6; `docs/plans/w6-c3/README.md` section 13). Each item is INVALID `manifest` unless
named otherwise:
- M1, a lockstep row (not a pair row): the `rtl=` value of the header line has no note, or its note is exactly
  `(standin good)` on `cyclesim`, or `(design <label>, x-initial zero)` or `(design <label>, x-initial seed <n>)` on
  `verilator` (label `[A-Za-z0-9._@+-]+`, n a decimal int without a leading zero). A core- or boundary-variant stand-in,
  or any other stand-in, is refused. The header has the word `faults=none` exactly once and no other `faults=` word.
  Measured real headers (`docs/plans/w4-n-bad/base/official/raw/`) are `rtl=cyclesim(standin good)`,
  `rtl=verilator(design <label>, x-initial zero)` and `faults=none`.
  Limit (W7 run-set runner; C.25 round 4): the raw output names neither the model nor the RTL commit; the Verilator
  label is the build directory's name (`docs/plans/w4-runset/run-set.sh`: `good`), not a commit; `run=` (the stimulus
  name, H.7) is compared with nothing. The manifest's `model` and `rtl` are tied to the files (`pins`) and the files
  to the raw outputs (G1), not the raw outputs to the commits.
- M2 (check `pin`): pin NAME `receipts`, at most once, PATH `tools/coverage/receipts.tsv` (C.1 round 4).
  `docs/plans/w4-runset/covmanifest.py` writes that line when `tools/coverage/receipts.tsv` exists; merge refuses a
  receipts pin line naming another path.
- H3: a `variant-model-only` line for a bin whose `tools/coverage/variants.tsv` row does not say `closes model-only`,
  or that has no row (C.27). Counting: a VARIANT hit counts only as C.27 says. "SIM and VARIANT hits come only from
  files of the RTL build" (above) stays for SIM bins; for VARIANT bins C.27 narrows it.
- L4: a *run row* is a `run` line that is not a pair row. "Exactly one run row on each side" and "two run rows with
  the same MD5 and SIDE" count run rows only; pair rows are counted per pair of stimuli. So B's stimulus has one run row
  and one pair row on each side, and RUN-038 can be official. The tool has read it so since round 2; the text now
  says it.
- L6, conditions a person checks, not the tool: that `sides` are the V2 sides is the owner's (design v1 §6.3); which
  VARIANT bins have an RTL build is the owner's, now in C.27's table (a tool constant); that the runner left no run of
  the plan out of the manifest is checked by the commit reviewer of the run set's records (M6, C.9 round 4).


Tightened 2026-12-15 (W7-C2 round 5; ruling W7-216; review-r2 R2-M2, R2-L3, R2-L5, R2-L7; `docs/plans/w7-c2/PLAN.md`
section 2). Each item is INVALID `manifest` unless named otherwise:
- R2-M2 (a): the manifest's seven `build` lines are the RTL build of `tools/lockstep/README.md` H.2 (定3), the tool
  constant `RTL_BUILD`: FIFO_DEPTH 8, PKT_HW 7 (0b111), LATCH_PRESENT 1, SHD_PRESENT 1 (0b001), INIT_RTL 1,
  FOLLOW_RTL 0, REC_DEPTH_LOG2 9, compared as ints. Another build is INVALID until an owner ruling changes the
  constant together with variants.tsv (C.27). The `build` row of the table above cites H.8.3; the values are H.2's
  (R2-L3; a citation, no verdict changes).
- R2-M2 (b), G1: the raw header of a lockstep or model-only row names the file's build.
  - Lockstep (H.7): the word `build=<name>=<v>` and the `<name>=<v>` words that follow, with lower-case names of the
    seven.
  - Model-only (diagrun.exe): the one word `build=<name>=<v>,...`.
  - Each of the file's `build` names occurs once and no other name occurs. The values are equal as ints (decimal, 0x
    or 0b, H.2).
  - Until round 5, a file of one build could cite the raw output of a run at another build.
- R2-L5, limits (C.25 round 5: the W7 run-set runner):
  - A lockstep header with no `rtl=` note is still admitted. lockstep.exe writes a note on both RTL sides. Refusing a
    header without one means first rewriting the round-4 fixtures (T84).
  - A pair file carries no hash of the run038 source.
  - A custom `--mapping` is not recorded in the raw output.
- R2-L7 (a person and runner condition): a report's statuses are closure statuses only if
  `docs/plans/w6-c3/checktables.py ROOT` passed on the same tree. A passing run prints
  `CHECKTABLES ... invalid=0 ... tool=<sha256>`, and that sha256 must be the report's tool. The runner of the official
  report runs it and keeps its output with the report (C.25 round 5). The tool cannot run it itself, because a stage
  has no git.
Tests: T100, T101 of `tools/coverage/tests/test_round5.py`, red first on the tool 4420734f
(`docs/plans/w7-c2/raw/local/r5-red-20261215.txt`). Measured on the real raws of `docs/plans/w4-n-bad/base/official/`
(12 lockstep, 1 model-only): every header passes (`docs/plans/w7-c2/raw/local/r5-real-records-20261215.txt`).


Tightened 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md` F4). INVALID `manifest`:
- F4, R2-M2 (b) as written ("no other name occurs"): round 5 read only the words after `build=` whose name was a
  lower-case build name and ignored every other word, so an extra `FIFO_DEPTH=6` after the build words, or
  `fifo_depth=6` before `build=`, passed. Now:
  - lockstep: the build words are `build=<name>=<v>` and the six words right after it, each `<name>=<v>` with a
    lower-case name of the seven (H.7's order of words; any order of the names);
  - model-only: the one `build=` word, as before;
  - no other word of the header has a build name, in any case, before its `=` (or as the whole word).
  Measured 2026-12-15 on the same 13 real raws: every header still passes (`docs/plans/w7-c2/raw/local/r6-measure-20261215.txt`).
Tests: T112 of `tools/coverage/tests/test_round6.py`.


Noted 2026-12-15 (W7-C2 round 8; role 丁's B03, `docs/plans/w7-c2e/README.md` section 4). Text only: no verdict
changes. A manifest `build NAME VALUE` line's VALUE is an int as C.3 defines it: `0` or a decimal number without leading
zeros. `build PKT_HW 0b111`, `0x7` or `07` is INVALID `manifest` ("build line is not NAME VALUE ... and an int"). This
is the tool's check since round 2 (`read_manifest`, `is_int`). "Compared as ints" in round 5 R2-M2 (a) compares such
decimal VALUEs with `RTL_BUILD`; only the raw header (R2-M2 (b)) also reads 0x and 0b, as H.2 writes them. Role 丁's
blind run measured the tool on reading A (B03 INVALID).

## C.17 The rtl-sim judge set (added 2026-12-02, W6-C3; review §3 11)

Tightened 2026-12-02. bins:245-247 (R1) names the judges of a SIM-OUT run: the host_if reference model (or, for runs
that inject raw OP-bus values, the injected OP list), the T7 decoder and the replay tool. An rtl-sim file is passing
only if it has `judge` lines PASS for `t7-decode`, for `replay`, and for `hostif-ref` or `injected-op` (other judge
lines may be added; every judge line must be PASS, C.5). A required judge without a line makes the run failing,
UNCOUNTED reason `judge=<NAME>:missing` (`judge=hostif-ref|injected-op:missing` for the alternative).


## C.18 Case-list table `tools/coverage/cases.tsv` (added 2026-12-02, W6-C3; review §3 3)

Tightened 2026-12-02. R7 freezes the declared case lists (bins:278-279); this is the file that holds them. Path
`DIR/tools/coverage/cases.tsv`, pinned by the manifest's `pin cases` line (C.16). Format as C.4 "Added"; line 1
exactly `id<TAB>cases<TAB>review`; one row per bin that has a predicate or monitor: a bins.tsv id (once), CASES in
the C.3 form, and `review` = `<path>:<line>` (path relative to `--root`) of the line of an independent review that
agrees with the case list against the bin's text: that line names the id and contains the word `AGREE`.

Check `cases` (C.6), official reports only. Each of these is INVALID: the format; an unknown id or an id twice; a
CASES that is not C.3; a row whose bin's how-reached starts with `Sweep:` and whose CASES is `none`; a review record
that is missing or does not name the id and AGREE; a `declare` whose CASES differs from its bin's row; a `declare`
of a bin without a row. A row is changed only under R7 by the owner (a new table, a new pin).


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3); D2, G4). Line 1 is now exactly
`id<TAB>cases<TAB>review<TAB>review_sha256`: `review_sha256` is the sha256 of the review file (64 lower-case hex). A
row whose review file has another sha256 is INVALID (check `cases`), so a record file changed after the table was
written invalidates every row that cites it. The pin line names `tools/coverage/cases.tsv` (C.16 round 3, D2).


Tightened 2026-12-03 (W6-C3 round 4; review H1, M3; `docs/plans/w6-c3/README.md` section 13). Line 1 is now exactly
`id<TAB>cases<TAB>bin_sha256<TAB>review<TAB>review_sha256`.
- H1: `bin_sha256` is the sha256 of the bin's bins.tsv line (its bytes without the LF) that the review judged. A row
  whose `bin_sha256` is not that of the bin's current line is INVALID (check `cases`): a bin text changed under R7 needs
  a new review and a new row. `docs/plans/w6-c3/mktables.py` writes the column from bins.tsv at the review file's first
  commit, and leaves out a row whose bin line changed since (STALE). On 2026-12-03: 394 rows, none stale.
- M3, the review record: line `review` is a table row: after removing blanks at both ends it starts and ends with `|`.
  Its first cell, blanks removed, is exactly the id (so a WAIT-004 line does not name T-004). Of its cells whose first
  word is `AGREE`, `DISAGREE` or `UNCLEAR`, the last one has the first word `AGREE`. A later DISAGREE cell refuses the
  line; an earlier one (a point resolved later in the row) does not. Measured (section 13 m4): the 394 lines cases.tsv
  cites all pass; 13 of them hold DISAGREE or UNCLEAR in an earlier cell.
- "Names the id" (C.15 `check`, C.20 `red` and `green`): the id as a whole token, not preceded by a letter, a digit or
  `-` and not followed by a letter or a digit.


Tightened 2026-12-15 (W7-C2 round 5; review-r2 R2-M5, R2-M4).
- R2-M5 (a): the deciding cell is the last cell whose first word is AGREE, DISAGREE or UNCLEAR (M3 above). It must
  hold none of these words: once, if, when, after, until, unless, provided, providing, pending, conditional,
  conditionally, subject, assuming, but, except (whole words, any case). Otherwise the row is INVALID `cases`, as a
  conditional agreement. Measured (PLAN.md m3): the 394 cited lines have six forms of deciding cell. None holds such a
  word, and all still pass.
- R2-M5 (b), checks a person makes, not the tool:
  - that a row's CASES is the list the review agreed with. The review records hold no list (PLAN.md m4).
  - the reading that an earlier DISAGREE or UNCLEAR cell was resolved later in the row.

  Destination: a fixed record line `CASES<TAB><id><TAB>AGREE<TAB>cases=<CASES><TAB>bin=<bin_sha256>`, written with role
  庚's REVIEW lines (C.25 round 5).
- R2-M4: `docs/plans/w6-c3/checktables.py` recomputes each row's `bin_sha256` from git, the way `mktables.py` writes
  it: the id's bins.tsv line at the first commit of the review file. A row whose value differs is INVALID `cases`. So
  mktables.py's output is checked, not trusted.
Tests: T102 of `tools/coverage/tests/test_round5.py`; TCheckR5 of `docs/plans/w6-c3/test_checktables.py`.


Tightened 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md` F3; `docs/plans/w7-c2/DISPATCH-3.md`).
- F3: "the first commit of the review file" (round 5, R2-M4) is the oldest commit that added it. `checktables.py` and
  `mktables.py` (its `first_add`) take the last line of `git log --diff-filter=A`, which lists the newest first. Round
  5 took `-1`, the latest add: a review file added, deleted and re-added after its bin's bins.tsv line changed was
  checked against the later line, which the review never judged. Such a row is now INVALID `cases` in checktables.
  Measured on the repository: checktables still gives invalid=0 (394 rows).
Tests: TCheckR6 of `docs/plans/w6-c3/test_checktables.py`.


Tightened 2026-12-15 (W7-C2 round 7; ruling W7-235; `docs/plans/w7-c2/review-r6.md` F-A). INVALID `cases` in
`docs/plans/w6-c3/checktables.py`:
- F-A: the review file's first commit (round 6) is a commit of the file, not of the cited record line. A review added
  while the bin had its current text, whose cited row was later rewritten (in place, or by a delete and re-add) while
  the bin had another text, passed round 6 if the bin text then went back (review-r6 R7 QA and QB). Now `bin_sha256`
  must also equal the sha256 of the id's bins.tsv line at the commit that last wrote the cited line,
  `git blame -L n,n --porcelain HEAD -- <path>`. The oldest-add check stays (a re-add left unchanged blames to the
  re-add commit, so it alone would miss review-r5 F3's input). `mktables.py` (its `line_commit`) leaves such a row out
  as `NOROW ... STALE`.
- Measured 2026-12-15: checktables on the repository still gives invalid=0 (394 rows); each of the 8 cited review
  files has one commit (review-r6).
- The closure tool is unchanged (sha256 eafe1292..., calibrated by R6 of 2026-12-15): it cannot run git (C.16 round 5,
  R2-L7), so this check lives in checktables, which C.16 round 5 makes part of an official closure.
Tests: TCheckR7 of `docs/plans/w6-c3/test_checktables.py`, red first (`docs/plans/w7-c2/raw/local/r7-red-20261215.txt`).


Tightened 2026-12-15 (W7-C2 round 6; `docs/plans/w7-c2/review-r5.md` F1, R2-M5 (a) residual). Each is INVALID `cases`:
- F1, the deciding cell (M3 above) is exactly `AGREE`, or `AGREE` followed by a citation in one of these forms, N being
  a section number `<digits>[.<digits>...]`: ` (resolved)`, ` (note N)`, ` (note: <lower-case word>, N)`; any of the
  three may be followed by `, low note` or `, low note N`. These are the six forms measured in the 394 cited lines
  (`AGREE`, `AGREE (resolved)`, `AGREE (note 1.1)`, `AGREE (resolved), low note 1.3`, `AGREE (note: lockstep, 1.1)`,
  `AGREE (resolved), low note`), with the section numbers generalised. Any other text in the deciding cell
  (`AGREE provisionally`, `AGREE iff ...`, `AGREE (TBD: ...)`, `AGREE (needs ...)`, `AGREE, though ...`) is refused.
- F1, condition words: once, if, iff, when, after, until, unless, provided, providing, pending, conditional,
  conditionally, subject, assuming, assume, assumes, but, except, provisional, provisionally, tentative, tentatively,
  tbd, todo, needs, need, requires, require, though, although, awaiting, await, waiting (whole words, any case; the
  15 words of round 5 and more). The deciding cell holds none of them (round 5, extended). A later cell of the row
  (after the deciding cell) whose first word, after characters that are not letters or digits, is one of them is
  refused; so is a later cell that starts with `only` followed by one of them or by `with`
  (`| DEC-003 | none | AGREE | only once case 2 is added |`).
- Measured 2026-12-15 (`docs/plans/w7-c2/raw/local/r6-measure-20261215.txt`): of the 394 cited lines, 51 hold a condition
  word somewhere in a later cell, where it describes the predicate ("HALTED only with a DOUT value.", "(X1 only if
  n1 = 0: negligible)"). One later cell starts with `Only` followed by `the` (PKRX-070). None starts with a condition
  word. All 394 still pass (checktables invalid=0).
- Limit (C.25 round 6): a condition stated inside a later cell, not at its start ("... this holds only once case 2 is
  added"), or in an earlier cell, is not refused. The words cannot separate it from the 51 lines above. That reading
  stays a person check, as in round 5 (R2-M5 (b)).
Tests: T111 of `tools/coverage/tests/test_round6.py`.


## C.19 Reviewed-predicate table `tools/coverage/reviewed.tsv` (added 2026-12-02, W6-C3; review §3 4, 8)

Tightened 2026-12-02. Path `DIR/tools/coverage/reviewed.tsv`, pinned by `pin reviewed`. Format as C.4 "Added";
line 1 exactly `id<TAB>batch<TAB>batch_sha256<TAB>lib_sha256<TAB>reviewer<TAB>date<TAB>verdict<TAB>record<TAB>plant`.

| field | content |
|---|---|
| `id` | a bins.tsv id |
| `batch` | the predicate's source file relative to `DIR/tools/coverage/` (e.g. `pred/b18_pkrx.ml`); it contains the id in double quotes |
| `batch_sha256` | sha256 of that file as reviewed |
| `lib_sha256` | sha256 of the batch's library as reviewed: of the text made of one line `<sha256><SP><SP><name><LF>` per other `.ml` or `.mli` file directly in the batch file's directory, in name order, leaving out every `b<NN>_*.ml` file and `covpred.ml` |
| `reviewer` | the reviewing role, a word (it did not write the predicate and has not seen the RTL) |
| `date` | `YYYY-MM-DD`, a calendar date |
| `verdict` | `AGREE` or `DISAGREE` |
| `record` | `<path>:<line>` of the review line: it names the id and contains the verdict word |
| `plant` | `<path>:<line>` of a line that names the id and contains `KILLED`: a plant on this predicate, written by the reviewer or by role 丁 without seeing the predicate code (design v1 §6.2 channel 2) |

Admission (official reports): a bin's hits count only if the table has an `AGREE` row for it whose `batch_sha256`
and `lib_sha256` equal the files under `--root`; otherwise they are uncounted, reason `superseded` if the bin has an
AGREE row of other hashes, else `unreviewed` (UNCOUNTED `passing:<reasons>`, C.9). Check `reviewed` (C.6): the format,
an unknown id, a batch file that is missing or does not contain the id, a record or plant line that does not name the
id and the word, are INVALID. The H.8 writer's `pred <batch>=<sha256>` header lines (review §3 4), which would tie each
file to its predicates directly, are the harness's change; until then the manifest's run set and `--root` are one tree.

Tightened 2026-12-02 (W6-C3 round 2): the H.8 writer now writes the `pred` lines (C.3, `tools/lockstep/README.md`
H.8.3), and an official report requires them to name the predicate files under `--root` (C.16 `pins`), so the
admission above is tied to the predicates each run used, not only to the tree.


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3); D1, D2, G4). Line 1 is now exactly
`id<TAB>batch<TAB>batch_sha256<TAB>lib_sha256<TAB>reviewer<TAB>date<TAB>verdict<TAB>record<TAB>record_sha256<TAB>plant<TAB>plant_sha256`:
`record_sha256` and `plant_sha256` are the sha256 of the record and plant files; another sha256 is INVALID (check
`reviewed`). `batch` follows C.4's path rule inside `--root/tools/coverage`. The pin line names
`tools/coverage/reviewed.tsv` (D2).


Tightened 2026-12-03 (W6-C3 round 4; review H1, M3, M4, L6). Line 1 is now exactly
`id<TAB>batch<TAB>batch_sha256<TAB>lib_sha256<TAB>bin_sha256<TAB>reviewer<TAB>date<TAB>verdict<TAB>record<TAB>record_sha256<TAB>plant<TAB>plant_sha256`.
- H1: `bin_sha256` as in C.18 round 4: the bin text the review judged.
- M3, fixed record forms. Line `record` is exactly
  `REVIEW<TAB><id><TAB><verdict><TAB>batch=<batch_sha256><TAB>lib=<lib_sha256><TAB>bin=<bin_sha256>` with the row's own
  values. Line `plant` is exactly `PLANT<TAB><id><TAB>KILLED<TAB>batch=<batch_sha256>`. Else INVALID `reviewed`. A
  record names the hashes it judged, so a row copied to new hashes cannot cite the old record.
- M3, admission (official reports): of the rows of a bin whose `batch_sha256`, `lib_sha256` and `bin_sha256` are the
  current ones (the batch file and its library under `--root`, the bin's bins.tsv line), the last one in file order
  decides. AGREE admits; DISAGREE blocks the bin, UNCOUNTED reason `disagreed` (C.9 round 4). With no such row the
  reason is `superseded` if the bin has an AGREE row of other hashes, else `unreviewed`.
- M4: `lib_sha256` is the sha256 of the text made of one line `<sha256><SP><SP><name><LF>` per `.ml` or `.mli` file
  directly in the batch file's directory except the batch file itself (the other batch files and `covpred.ml`
  included), and per file `dune` there, in name order. A change of any of them leaves the row's hashes stale
  (`superseded`) until a new row with a new REVIEW record. A change row (C.20) is needed for a new `batch_sha256` only.
  Measured (section 13 m3): 9 batch files name another batch's module.
- L6, conditions a person checks, not the tool: that `reviewer` did not write the predicate and has not seen the RTL,
  and that the plant was written by the reviewer or by role 丁 without seeing the predicate code. The commit reviewer
  of the row checks them (who adds rows: C.24 round 4).


Tightened 2026-12-15 (W7-C2 round 5; review-r2 R2-L6; role 丁's R3-O1).
- R2-L6, the hash: `lib_sha256` is the round-4 text followed by one line per Pred helper file of the lockstep library
  under `--root`, in this order: `tools/lockstep/src/pred.ml`, then `tools/lockstep/src/pred.mli`. Each line is
  `<sha256><SP><SP><path><LF>`, or `missing<SP><SP><path><LF>` when the file is not there. A change of a helper leaves
  every row's hashes stale (`superseded`) until new rows are written.
- R2-L6, subdirectories: a `dune` file in the batch's directory that names `include_subdirs` (whole word) makes every
  row of a batch in that directory INVALID `reviewed`. Its subdirectories would then be part of the library, and no
  hash covers them.
- R2-L6, staging: the helpers are read under `--root`, as the predicate directory is, and are not in `--list-refs`
  (C.26). A stage without them leaves every row superseded.
- R2-L6, limit: the predicates also call other modules of the lockstep library, and those are not hashed. The model
  library `modelrun_model` is pinned by the manifest's `model` commit (C.16).
- R3-O1, answered. Who writes rows is set by C.24 round 4: 庚, and 丁 for plants. That any edit in the predicate
  directory, or now of a Pred helper, stales every row is the design of M4: a stale row is uncounted, never a pass.
  - A library-only change is a new row whose `batch_sha256` equals an earlier AGREE row's. Its re-review examines the
    diff of the library from that row's `lib_sha256` to the current one. Its REVIEW line names the new hashes (M3). No
    change row is needed (C.20).
  - Order: the rows are written after the last predicate edit before the official run (`docs/plans/w7-c2/PLAN.md`
    S12-5).
  - Narrowing `lib_sha256` to the modules a batch uses would be a loosening, so it needs an owner ruling.
Tests: T103 of `tools/coverage/tests/test_round5.py`.


Noted 2026-12-15 (W7-C2 round 6; `docs/plans/w7-c2/review-r5.md` F5). A test, no verdict change: T103
`test_helper_changed_after_review` was red only on a tool without the helper lines, because the round-4 library hash
it writes is stale on the round-5 tool before pred.ml changes. It now also writes a row with the round-5 hash, checks
that the row counts, changes pred.ml and checks that the row is superseded. It is red on a tool that ignores pred.ml's
content: one whose pred.ml line is fixed fails after the change, one without the line fails before it
(`docs/plans/w7-c2/raw/local/r6-red-20261215.txt`).


Tightened 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md` Q3).
- Q3: a row whose `lib_sha256` has a Pred-helper line `missing` is INVALID `reviewed` when the tree it is read on
  lacks the same helpers (clause added 2026-12-15, W7-C2 round 7, review-r6 F-B; text only: a row hashed with only
  pred.ml missing and read on a tree that lacks pred.mli too does not match, so it is superseded and never counted,
  not INVALID). The tool sees this when a
  helper file is missing under `--root` and the row's `lib_sha256` equals the library hash it computes there (that hash
  has the `missing` line). Until round 6 such a row was admitted on any tree that also lacked the helper. A row hashed
  with a `missing` line and read on a tree that has the helpers does not match its library hash, so it is superseded
  and never counted (round 5; guard test `test_missing_row_on_full_tree`).
- The test fixtures' `--root` now holds stub Pred helper files (TBase, "corrected 2026-12-15"; neutral on the round-5
  tool, `docs/plans/w7-c2/raw/local/r6-fixtures-on-r5-20261215.txt`).
Tests: T113 of `tools/coverage/tests/test_round6.py`.


## C.20 Change table `tools/coverage/changes.tsv` (added 2026-12-02, W6-C3; review §3 5)

Tightened 2026-12-02. Path `DIR/tools/coverage/changes.tsv`, pinned by `pin changes`. Format as C.4 "Added"; line 1
exactly `id<TAB>old_sha256<TAB>new_sha256<TAB>why<TAB>red<TAB>green<TAB>review`: `why` free text; `red` the path:line
of a check line on the old version that names the id and contains `WRONG`; `green` of a line on the new version that
names the id and contains `OK`; `review` a line that names the id and contains `AGREE`. Check `changes` (C.6),
official reports only: the format; every AGREE row of reviewed.tsv for a bin, after the bin's first AGREE row (file
order), whose `batch_sha256` differs from all earlier AGREE rows of the bin needs a change row of the bin with that
`new_sha256` and an `old_sha256` of an earlier AGREE row; else INVALID. A corrected expectation with an unchanged
predicate is a row with `old_sha256` = `new_sha256`.


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3); D2, G4; item 7). Line 1 is now exactly
`id<TAB>old_sha256<TAB>new_sha256<TAB>why<TAB>red<TAB>red_sha256<TAB>green<TAB>green_sha256<TAB>review<TAB>review_sha256`:
each `*_sha256` is the sha256 of the file its record names; another sha256 is INVALID (check `changes`). The tool
verifies the words: line `red` names the id and contains the word `WRONG`, line `green` names the id and contains
`OK`, line `review` names the id and contains `AGREE` (each a whole word; else INVALID `changes`); it has done so since
round 1, the text now says it. The pin line names `tools/coverage/changes.tsv` (D2).


Tightened 2026-12-03 (W6-C3 round 4; review H1, M3). Line 1 is now exactly
`id<TAB>old_sha256<TAB>new_sha256<TAB>bin_sha256<TAB>why<TAB>red<TAB>red_sha256<TAB>green<TAB>green_sha256<TAB>review<TAB>review_sha256`.
`bin_sha256` is the bin text the change was judged against (C.18 round 4). Line `review` is exactly
`REVIEW<TAB><id><TAB>AGREE<TAB>batch=<new_sha256><TAB>lib=<64 hex><TAB>bin=<bin_sha256>`, the REVIEW form of C.19 round
4 naming the new version. `red` and `green` keep their words (WRONG, OK; the id named as C.18 round 4 says). A new
AGREE row of reviewed.tsv (a `batch_sha256` that no earlier AGREE row of the bin has) needs a change row of the bin with
that `new_sha256`, an `old_sha256` of an earlier AGREE row and the new row's `bin_sha256`; else INVALID `changes`.


Restated 2026-12-15 (W7-C2 round 5; review-r2 R2-L4). This is a re-reading of the round-4 text and changes no
verdict. A bin's first AGREE row (file order) needs no change row. "A new AGREE row" in round 4 means an AGREE row after
the bin's first whose `batch_sha256` no earlier AGREE row of the bin has. The tool has read it so since round 1. Test:
T102 `test_first_agree_row_needs_no_change_row`, green on the tool 4420734f and on this one.


## C.21 Proof-property table `tools/coverage/props.tsv` and receipt format 2 (added 2026-12-02, W6-C3; review §3 6, 13)

Tightened 2026-12-02. Path `DIR/tools/coverage/props.tsv`, fixed; its sha256 is the constant `PROPS_SHA256` of the
tool (a change is an owner ruling under R7 and a tool change). Line 1 exactly `id<TAB>property<TAB>source`; one row
per property that closes a FORMAL bin (kind after C.14); `property` a word; `source` free text (where the bin names
it). Every FORMAL bin has at least one row; a row of a bin that is not FORMAL is an error (check `props`).

The receipt list (C.4) has a second format: line 1 exactly
`id<TAB>property<TAB>method<TAB>bound<TAB>commit<TAB>date<TAB>receipt<TAB>sha256<TAB>result_line<TAB>rtl`, 10 fields,
C.4's rules plus: `sha256` the receipt file's (64 lower-case hex), `result_line` an int, `rtl` the proved RTL commit
(40 lower-case hex). Line `result_line` of the receipt file must be exactly
`PROOF<TAB>PASS<TAB><id><TAB><property><TAB><bound><TAB>rtl=<rtl>` with the line's own fields; a line whose file has
another sha256, or whose `result_line` is not that line, is a `receipts` failure. Two identical lines (any format)
are a `receipts` failure (review §3 23).

Status (C.7, in every report): a FORMAL bin is CLOSED-FORMAL iff every property of its props.tsv rows has a format-2
line with that id and property and `bound unbounded`. A format-1 line is printed (BIN receipt cell, SUPPORT) and never
closes a bin. A bounded proof leaves the bin FORMAL-OPEN and the verdict INCOMPLETE; turning it into an exclusion is
an R7 change by the owner (review §3 13), never a status of its own.


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2) and (3); D2, G3). props.tsv has the fixed path
`tools/coverage/props.tsv` and no manifest pin line (its sha256 is the tool constant `PROPS_SHA256`; the report prints
`PIN<TAB>props<TAB>tools/coverage/props.tsv<TAB>sha256=<h><TAB>match|MISMATCH`). The receipt paths follow C.4's path
rule.

`docs/plans/w4-runset/binstatus.py` check (h) (G3): a bin with status CLOSED-FORMAL in a closure report rests on a
format-2 receipt: the report's `RECEIPTS` line is not `none`, and the BIN line's receipt cell has an entry
`<receipt>@<commit>:unbounded:<date>:<method>:<property>:rtl=<40 hex>` (the cell form of `closure_report.py`
receipt_cell); else CHECK FAIL (h). With its option `--root DIR` it also requires `DIR/tools/coverage/props.tsv` to be
the file of the report's `PIN props` line, an entry for every property that table lists for the bin, and in each
entry's receipt file (C.4's path rule under DIR) the line `PROOF<TAB>PASS<TAB><id><TAB><property><TAB>unbounded<TAB>rtl=<rtl>`.
Limit: binstatus reads a report, not the receipt list; it does not re-check the list's sha256 and `result_line`
(the closure tool did, C.4/C.21 above), and without `--root` it does not open the receipt files (its SUMMARY says
`receipts=report-only`, with `--root` `receipts=root`). Until round 3 a report with a CLOSED-FORMAL bin and
`RECEIPTS none` passed binstatus (role 丁's B10).


Tightened 2026-12-03 (W6-C3 round 4; review H2, L3, L5, M2; ruling W6-64 X2; `docs/plans/w6-c3/README.md` section 13). Each item is a `receipts`
failure unless named otherwise:
- H2, L5: a format-2 line's `commit` is 40 lower-case hex: the commit staged for the build-machine run whose raw
  output is the receipt file. The receipt file is that raw output, anchored as a calibration raw is (C.23 round 4):
  its path is `docs/plans/<package>/raw/<name>`; it has exactly one line `# staged commit <commit>`; exactly one line of
  `docs/plans/<package>/bm-runs.txt` has the word `raw/<name>`, and that line has the words `rc=0` and
  `staged=<commit>`; after line `result_line` the file has exactly one `bm-run: container rc=0 ...` line, and that
  line's image is an image ID of `env/versions.env`.
- H2: line `result_line` is the only line of the receipt file that starts with `PROOF` (a later `PROOF<TAB>FAIL`, or a
  second PASS line of a retry, is refused), and no line of the file holds a whole word `FAIL`, `FAILED`, `ERROR`,
  `UNKNOWN` or `TIMEOUT` (upper case, not part of a longer word).
- L5: a format-2 line with `bound unbounded` whose `method` holds the word `BMC` (any case) is refused: a bounded
  method does not prove an unbounded property.
- L3, answered: "Every FORMAL bin has at least one row" (above) is a `props` failure. The tool reports a FORMAL bin
  without a props.tsv row as INVALID `props` ("FORMAL bin <id> has no property"), so no FORMAL bin closes on an empty
  property set (test T90 of `tools/coverage/tests/test_round4.py`).
- M2 (C.16 round 4): in an official report the receipt list is `tools/coverage/receipts.tsv`, pinned by `pin receipts`.
- X2, `docs/plans/w4-runset/binstatus.py` check (h): a bin with status CLOSED-FORMAL fails (h) without `--root`, so a
  report with a CLOSED-FORMAL bin passes binstatus only with `receipts=root`. With `--root`, each receipt file's PASS
  line is also its only line that starts with `PROOF`, and no line of it has one of the words above. Callers measured
  2026-12-03 (`git grep binstatus`, `docs/plans/w6-e6/` not read): `docs/plans/w4-runset/job5.sh`, `job6.sh`,
  `job7.sh`, `test-binstatus.sh`, `docs/plans/w4-judgefix/test-binstatus2.sh`, `docs/plans/w4-ding8/cases.py`. None
  passes `--root` and none reads a report with a CLOSED-FORMAL bin (no receipt list exists yet), so none changes its
  result now.
Limit (as C.23 round 4): an anchored receipt is a committed record, not a signature. `docs/plans/w6-c3/checktables.py`
adds what git can show (the commit exists; the receipt is committed unchanged). A receipt written by hand, committed
with a matching bm-runs.txt line, a real commit and a real image ID, still passes; the review of the commit that adds
the row is what checks it.


Tightened 2026-12-15 (W7-C2 round 5; review-r2 R2-L7, R2-M3, R2-M4; role 丁's R3-G1, R3-G2, R3-G3). Each item is a
`receipts` failure unless named otherwise:
- R3-G1, R3-G2, PROOF lines: a PROOF line is a line that starts with `PROOF` (round 4). It is also a line that, after
  an optional part prefix `<word>| ` and any characters that are not letters or digits, starts with `proof` in any case,
  followed by a TAB, or by blanks and the word `pass` or `fail`. Line `result_line` must be the only PROOF line. A line
  such as `proof log` is not a PROOF line.
- R2-L7, R3-G2, failure words: no line of the receipt holds, as a whole word in any case, FAIL, FAILED, FAILURE,
  ERROR, UNKNOWN, TIMEOUT, CEX, UNSAFE or FALSIFIED. For this rule a hyphen joins words, so the property name
  `p1-timeout-path` holds no failure word. The round-4 rule (upper case, a hyphen separates words) still applies too.
- R3-G3, the image: the image of the `bm-run: container rc=0` line is one the tool pins. The constant `BM_IMAGES` holds
  the values of `PROTOEMU_HDL_IMAGE_ID` and `PROTOEMU_JUDGE_IMAGE_ID` as of 2026-12-15. env/versions.env under `--root`
  must also have that same `KEY=value` line. A key added to env/versions.env under `--root` admits nothing. A new image
  is a tool change (C.23).
- R2-M3, the RTL (`docs/plans/w6-c3/checktables.py`, which needs git): the receipt's `commit` and `rtl` are both commits
  of the repository, with the same `hw` and `tt` trees. A tree missing on both sides counts as the same.
- binstatus.py check (h), with `--root`, applies the PROOF-line and failure-word rules above.
- R2-M4, the PROOF producer: held (C.25 round 5).
  - Measured 2026-12-15: the W7 producers `test/formal/run_formal.py` (l.857-861) and `test/formal/f4_pin.py` print
    `PROOF-PROPS` lines after the PASS line. Such a line starts with `PROOF`, so under round 4 any receipt of theirs is
    a `receipts` failure.
  - Admitting PROOF-PROPS lines is a loosening, which needs an owner ruling. The other way is for the producer to name
    the line otherwise.
  - The producers' PASS rule (run_formal.py: the one `--official` job got its expected `pass`) is not in this contract.
    Naming it waits for that decision. So does pinning the producer's sha256 at the staged commit, as C.23 round 5 does
    for R6.
Tests: T104 and T106 of `tools/coverage/tests/test_round5.py`; TCheckR5; TBinstatusR5 of
`docs/plans/w4-runset/test_binstatus.py`.


Tightened 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md` F2). A `receipts` failure:
- F2, the method rule ("unbounded only for an unbounded method"): a format-2 line with `bound unbounded` is admitted
  only if its `method`, the whole field, is one of `k-induction`, `kind`, `pdr`, `abc pdr`, `prove` (case ignored; the
  tool constant `UNBOUNDED_METHODS`). Every other method is refused with `unbounded`: the bounded forms the W7
  producers use or could print (`bmc`, `bmc3`, `abc bmc3`, `smtbmc`, `abc sim3`, `sim3`, `cover`, any case), an engine
  line such as `smtbmc yices`, and free text such as `structural script`. A bound `depth=N` is admitted with any
  method, as before (the bin stays FORMAL-OPEN). The round-4 L5 rule (the word BMC) still applies too.
- Why a list of admitted methods and not a list of refused words: a refused-word list misses the next spelling (round
  5 refused only `bmc`; review-r5 R7 P3 passed `abc bmc3`, `smtbmc`, `abc sim3`). The list changes no verdict of an
  existing valid receipt. Measured 2026-12-15: the repository has no receipts.tsv, and every positive format-2 fixture
  of the suites uses `k-induction`. In the W7 producer, the bound is `unbounded` only for an SBY `prove` job
  (`test/formal/jobs.py`: `bound="unbounded" if mode == "prove"`), whose engines are `abc pdr` or `smtbmc yices`
  (k-induction). Its receipt row names `abc pdr` or `pdr`, or `k-induction`, `kind` or `prove`, not the engine line.
- A new unbounded method is a tool change (C.24), with a new R6 (C.23).
Tests: T110 of `tools/coverage/tests/test_round6.py`.


Tightened 2026-12-15 (W7-C2 round 8; owner ruling W7-217 on Q30 (a); rulings W7-238, W7-241;
`docs/plans/w7-c2/DISPATCH-5.md`; role 丁's G-P09, G-F08/F11 and I07, `docs/plans/w7-c2e/README.md` sections 4-5). This
settles the round-5 R2-M4 item above and the C.25 round-5 row "the proof-receipt producer". Each item is a `receipts`
failure unless named otherwise:
- The producers' line is renamed. `test/formal/run_formal.py` and `test/formal/f4_pin.py` print `PROPS-SHA256<TAB><id>
  <TAB><property><TAB><props path><TAB>sha256=<64 hex>` after the PASS line, one per props file of the job. Until
  round 8 they printed `PROOF-PROPS`. That line starts with `PROOF`, so round 4 refused every receipt of theirs. The
  owner chose the rename over a loosening of this rule (W7-217). `test/formal/f5_run.py` and `test/formal/n1_run.py`
  print the line through `run_formal.main` and print it renamed too. Test: `test/formal/selftest/test_view_hashes.py`.
- The producers' PASS rule. In official mode (`--official ID:PROPERTY --rtl COMMIT`, exactly one job) a producer
  prints the PASS line only if that one job is expected to pass and ended OK: SBY's status PASS, no pairing problem,
  no assertion failure in the start simulation, no undriven wire. f4_pin.py also needs its pin guard. Then it prints
  the PASS line, the job's PROPS-SHA256 lines and `FORMAL SUMMARY ok=1 wrong=0`.
- A fixed receipt form. Every line of a format-2 receipt file must be one of these full-line forms, and the lines must
  come in this order (tool constants `RECEIPT_FORMS`, `RECEIPT_ORDER_RE`; measured from the producers' code and the
  official run `docs/plans/w7-zrerun/raw/w7zr-off.txt`; the earlier `docs/plans/w7-f4/raw/r3off.txt` came from an
  earlier f4_pin.py without the freeze line, so it has two F4PIN lines, not the pinned producer's three):
  1. `# staged commit <40 hex>` (the wrapper, round 4), first;
  2. at most one `bm-run: queue prio=<1-6> ahead=<int>` (env/remote/bm-lock.sh);
  3. none, or exactly these three f4_pin.py lines in order: `F4PIN job=<job> freeze ok (<n> props file(s) as in
     props/MANIFEST.sha256)`, `F4PIN job=<job> nets=<-|_N,...> ok`, `F4PIN job=<job> keys ok`;
  4. one `FJOB <job> expect=pass got=PASS OK`;
  5. its detail line: five blanks, then `mode=<prove|bmc> engine=<word> depth=<int> init=<word>`, an optional
     ` [<label>]` (no `]` in it), an optional ` opts=<a,b>`, then ` max_step=<int|-> wall_s=<int>.<digit>
     maxrss_mib=<int|n/a> cgroup_peak_mib=<int|n/a> traces=<int> sim_assert_warnings=0`, an optional
     ` start_sim_write_warnings=<int>`, then ` cells_assert=<int> cells_assume=<int> cells_cover=<int>`. There is no
     `fail_step=` and no ` | <why>` part; both appear only for a job that did not end OK;
  6. one or more VIEW lines: five blanks, `VIEW `, a first word of `M1`, `source`, `view`, `props`, `S1`, `S4`, `start`,
     `core-view`, `binding:`, `copy`, `part`, `part_cut.vh` or `F4PIN`, a blank, then printable ASCII without a TAB.
     There is no `plant` and no `WITNESS` line: a planted chip is not the RTL, and a witness job never passes;
  7. the PASS line, line `result_line`, exactly as above;
  8. zero or more PROPS-SHA256 lines, `<props path>` being `props/<name>` or `selftest/<name>`;
  9. `FORMAL SUMMARY ok=1 wrong=0`;
  10. the `bm-run: container rc=0 ...` line of round 4, last.
  In addition, the F4PIN lines name the FJOB line's job, and the PROPS-SHA256 lines name the receipt line's `id` and
  `property`. The detail line says `mode=prove` for bound `unbounded`. For `depth=N` it says `mode=bmc` and
  `depth=N`. Any other line is refused: a comment or log line, an empty line, a second job, `PROOF-PROPS`, round 3's
  `== ...` lines, the bm2 wrapper's lines. The PROOF-line rule and the failure words of rounds 4 and 5 still apply to
  every line. So the blind cases `Proof: unproven` (P09), `fail-unknown` (F08), `CEX-free` (F11), `cex-found` and
  `PROOF-PROPS halted-op-lemma` (P02) are refused.
- Why a closed form and no more words: rounds 4 to 6 each added refused words, and each round's blind tester found the
  next spelling. The form lists what the producers print. Anything else is refused, whatever its words.
- The producers are pinned. The tool constant `PROOF_PRODUCERS` holds the sha256 of `test/formal/run_formal.py`
  (efa553cd...) and `test/formal/f4_pin.py` (eb59968e...) as of the rename commit be523fcda. A format-2 row's `commit`
  is its staged commit (round 4). `docs/plans/w6-c3/checktables.py` checks that this commit holds both files with
  these sha256, as C.23 round 5 does for R6. The tool cannot see git, so this needs a passing checktables run (C.16
  round 5). A change of either producer is a tool change and needs a new R6 (C.23).
- What is not pinned, and why. `test/formal/jobs.py` and its job tables are not pinned: every formal round adds jobs
  (852 on 2026-12-15). The two job fields a receipt relies on are checked through its lines instead: the bound, by the
  detail line's mode and depth; the expected outcome, by `expect=pass` of the FJOB line. The props files are named by
  path and sha256 in the PROPS-SHA256 lines, which no check compares with the files at the staged commit.
- Measured 2026-12-15. The producer lines of w7zr-off (12 lines), with the props lines renamed and between a
  staged-commit line and a first-machine container line, are a valid receipt that closes LONG-008. So is the output of
  both producers run here on the self-test job `st_ok_pdr_pass` with a stand-in SBY. The kept raws of w7zr-off and
  r3off are no receipts: they hold bm2 wrapper lines, round3.sh's `==` lines and PROOF-PROPS, and their container line
  ends in ` host=bm2`, which round 4's exact container line refuses already (measured in `docs/plans/w7-c2/STATUS.txt`,
  round 6). A receipt run therefore stages the producer alone under
  a wrapper that writes only the staged-commit line, on the first build machine (env/remote/bm-run.sh).
- Limits. The text after a VIEW line's first word and the detail line's label are free; the failure words still
  apply to them. A job's VIEW lines are not matched to its view kind. The detail line's engine is not matched to the
  row's `method`. A producer prints a bounded job's bound as `<mode><depth>` (`bmc20`), not `depth=N`, so no producer
  output gives a bounded format-2 line. That changes no status: a bounded line closes nothing (above).
  `docs/plans/w4-runset/binstatus.py` check (h) keeps the round-5 rules (PROOF lines, words) and does not apply the
  form; a report with a CLOSED-FORMAL bin passes the tool's form check first.
- I07, env/versions.env holding the same key twice is refused (here for a receipt's image, C.23 round 8 for the
  calibration raw). A key is a line's `NAME=` start, after optional blanks and `export `. A shell keeps the later line,
  so the pinned `KEY=value` line could be overridden while round 5's check still found it. The repository's
  env/versions.env holds no key twice.
Tests: T120 and T122 of `tools/coverage/tests/test_round8.py`; TCheckR8 of `docs/plans/w6-c3/test_checktables.py`; the
corrected T104 control of `test_round5.py`. Red first on the tool eafe1292 and checktables c7c39b75
(`docs/plans/w7-c2/raw/local/r8-red-20261215.txt`). The fixtures of the suites were first corrected to the form,
neutral on eafe1292 (`r8-fixtures-on-r7-20261215.txt`).

Tightened 2026-12-15 (W7-C2 round 9; rulings W7-247, W7-260; `docs/plans/w7-c2/DISPATCH-7.md` items 2-8; the third
reader's F-1, F-2, F-4, `docs/plans/w7-c2/review-r8.md`; role 丁's blind round 2, `docs/plans/w7-c2e/README.md`
section 7.5). Each item is a `receipts` failure unless named otherwise:
- F-2, planted views. A VIEW line whose text holds `plant` in any case, also inside a word (`planted`, `unplanted`,
  `implant`), is refused. Round 8 refused only the chip view's `VIEW plant ...` line (its first word is not in the
  form). The part view prints a plant inside `VIEW copy a: ... (source + plant <name> sha256=...)` and the core view
  inside `VIEW core-view ... planted hw variant`; both are refused now. README item 6 of round 8 ("a planted chip is
  not the RTL") holds for every view. The detail label is not checked for `plant`: real control jobs' labels say
  `the unplanted chip`.
- Free text (blind 7.5 G2-V02, G2-V03, G2-V06, G2-V07, round-1 F08, F11; review-r8 D2a-D2c). In the free text of each
  VIEW line (the text after `VIEW `) and in the detail line's label (` [<label>]`):
  - no failure word of the list `FREE_WORD9`, in any case: the round-5 words FAIL, FAILED, FAILURE, ERROR, UNKNOWN,
    TIMEOUT, CEX, UNSAFE, FALSIFIED, and UNPROVEN, UNPROVED and the producer's own non-PASS words WRONG, NOSTATUS,
    PAIRING, UNDRIVEN, UNREACHED. Here a hyphen, a bracket and every other character that is not a letter, digit or
    underscore separates words, so `fail-unknown`, `cex-found`, `CEX-free`, `[fail-unknown]`, `x[timeout-3]` and
    `unproven` are refused. An underscore joins words, as in identifiers and file names: the props file
    `props/vc_wrong_index.svh` holds no word WRONG. Outside the free parts the round-5 rule is unchanged (a hyphen
    joins words), so the property `p1-timeout-path` in the PASS and PROPS-SHA256 lines stays admitted.
  - not the PASS line's form: `proof`, any characters that are not letters or digits, `pass`, in any case
    (`VIEW copy PROOF PASS RUN-036 ...`, `proof: pass`, `Proof_PASS`).
  - This settles the C.25 round-8 held point "free text of VIEW lines and the detail label" for result words. What is
    left of it is in C.25 round 9.
  - Measured 2026-12-15, the green set: every distinct VIEW line and label of a job that ended `expect=pass got=PASS
    OK` in the repository's committed raws (git grep `FJOB ` under docs/plans and test, the blind testers' synthetic
    bases left out). Of 316 distinct VIEW lines, 273 are lines of the round-8 form. 9 of these hold `plant` (none of
    a prove job: review-r8 counted 0 of 230 prove/pass jobs with a plant) and 1 is the `sha256=UNKNOWN` line of F-4.
    The other 263 VIEW lines and all 84 distinct labels are admitted by every round-9 rule (T132 controls). So are
    the LONG-008 receipt and the producers' own runs (T131 control, test_round8 producer controls).
- Blind D07, one PROPS-SHA256 line per props file. Two PROPS-SHA256 lines that name the same props path (identical
  or not) are refused. The producer prints one line per props file of the job (run_formal.py, official mode).
- W7-242 gap, the props files (checktables.py, which has git): each PROPS-SHA256 line's sha256 must be the sha256 of
  `test/formal/<props path>` at the receipt's staged commit (`git show <commit>:test/formal/<path>`). A missing file
  or another sha256 is refused. Measured: LONG-008's three lines equal the files at 414db86e.
- W7-242 gap, binstatus.py check (h). With `--root`, check (h) applies this form to each receipt file. It loads
  `tools/coverage/closure_report.py` of the repository that binstatus.py is in (never from `--root`) and calls its
  `receipt_form_problems`, with `result_line` the PASS line's line. A receipt the tool refuses for its form fails (h).
  A tool that cannot be loaded fails (h). Round 8's limit "binstatus.py check (h) keeps the round-5 rules" is closed.
  binstatus still does not check the bm-run anchor, the images or the receipt list's sha256; the tool does.
- F-4, the producer. f4_pin.py's rewrite of the `<file> sha256=` values in the VIEW lines of a V-PART extension job
  (share, xcut, cutw) looked every name up by its basename. The VIEW source line names `tt/src/protoemu_chip.v`, a
  path, so it printed `sha256=UNKNOWN`, which the failure words refuse. The 11 prove/pass jobs with extensions could
  give no receipt (t1m_kind, t1m_pdr, t2s_kind, t2s_pdr, t2s_kind_f, t2s_pdr_f, t1m_kind_f, t1m_pdr_f, t1m_cti,
  t1m_lem_kind, t1m_lem_pdr). Now a name with a `/` is hashed by its path under `--root`; a bare name is still a file
  of the view directory, hashed after the extensions. Red first in `f4_pin.py --selftest` (case "view sha", t1m_kind
  and t2s_kind; t4p_bmc3_f3 without extensions is the control). `PROOF_PRODUCERS` pins the fixed f4_pin.py
  (1151e871..., was eb59968e...): a changed producer is a tool change (C.24). A receipt staged on a commit with the
  old f4_pin.py is refused by checktables from now on. LONG-008's receipt was made again on 2026-12-15 at commit
  cf4d4557 by `docs/plans/w7-rc/rcrun.sh` unchanged (`docs/plans/w7-rc/raw/l9off-20261215225107.txt`, PASS line 18);
  `receipts.tsv` names it, and checktables and the tool accept it (`docs/plans/w7-c2/raw/local/r9-receipt-20261215.txt`).
- Known limit, F-4 (b): the prove/pass job f3r4_pdr_h3_noht has a label that is not ASCII (`W定5 (d): ...`). The tool
  decodes a receipt as ASCII with replacement characters, and the label class refuses them. Its receipt stays
  refused. No job list changes here (W定6); renaming the label is for the job's owner. The bmc job f2_hop_bmc_reset
  has the same label form but gives no unbounded receipt anyway.
- F-1, what the producer pin proves. checktables checks that the staged commit holds run_formal.py and f4_pin.py with
  the pinned sha256. That proves the two files are present at that commit. It does not prove that the receipt is their
  output. The form refuses every line that would name what ran. A program in the staged tree can import run_formal,
  replace a part of it (`run_job`, for example) and print lines of the form without SBY. The defence is the person
  check of the staged commit and its bm-runs.txt line (C.25 round 4, "hand-written anchored raws"). These drivers and
  modules are not pinned (each can print the producer's lines, or runs inside a producer):
  - `test/formal/jobs.py` and its job tables `test/formal/jobs_*.py` (why: round 8, above);
  - `test/formal/props_freeze.py`, which f4_pin.py imports (the props freeze check);
  - `test/formal/f5_run.py` and `test/formal/n1_run.py`, which print through `run_formal.main` (the `fsa`/`shd` jobs
    need them);
  - `test/formal/f2_pin.py`, `test/formal/f3_pinrun.py` and `test/formal/f3_cert.py`, which import run_formal;
  - the scripts under `docs/plans/w7-f*/` that import the producers (for example `docs/plans/w7-f8/gate_e.py`,
    `docs/plans/w7-f8/c1/c1smoke.py`), and the self-test drivers.
  A receipt made through any of them shows nothing of that in its lines.
- Bounded runs give no receipt. A bounded job's `bound` field is `<mode><depth>` (`bmc20`; test/formal/jobs.py
  `job()`), and the official PASS line prints that field. So a bmc job's PASS line says `bmc20`, not `depth=20`, and
  is never the PASS line of a `depth=N` row (round 8, Limits). No producer output gives a bounded format-2 receipt.
  That changes no status, because a bounded line closes nothing.
- How the tool reads the I07 key rule (blind 7.5, ambiguous cases; text only, no code change). A key is the name
  before `=` after optional blanks and an optional `export` followed by blanks, as a shell reads it. A blank is a
  space or a TAB, and `export` may be followed by any number of blanks. So a TAB-indented `PROTOEMU_HDL_IMAGE_ID=...`
  (E06) and `export  PROTOEMU_HDL_IMAGE_ID=...` with two blanks (E08) are the same key, and a second such line is
  refused. Keys are case-sensitive, as in a shell: `protoemu_hdl_image_id=...` (E05) is another key and admitted. `KEY
  =x` (a blank before `=`, E07) is no assignment and admitted.
Tests: T131-T133 of `tools/coverage/tests/test_round9.py`; TBinstatusR9 of `docs/plans/w4-runset/test_binstatus.py`;
TCheckR9 of `docs/plans/w6-c3/test_checktables.py`; the "view sha" cases of `f4_pin.py --selftest`. Red first on the
tool ca649ed7, binstatus f9cf12aa, checktables 351e816a and f4_pin.py eb59968e
(`docs/plans/w7-c2/raw/local/r9-red-20261215.txt`). The fixtures of test_binstatus and test_checktables were first
corrected to the form and to a committed props file, neutral on those tools (`r9-fixtures-on-r8-20261215.txt`).
test_round8's test_other_lines and test_fjob_line got corrected docstrings, and test_fjob_line also asserts the form's
reason (review-r8 F-5).

## C.22 Deferred-bin table `tools/coverage/held.tsv` (added 2026-12-02, W6-C3; review §3 17)

Tightened 2026-12-02. Path `DIR/tools/coverage/held.tsv`, fixed; sha256 = the constant `HELD_SHA256`. Line 1
exactly `id<TAB>question<TAB>where`; a row per bin held by an open owner question (a bins.tsv id, once). Check `held`
(C.6), every report: a `declare` of a held bin is INVALID. A bin leaves the table only by an owner ruling under R7
(a tool change). At creation the table has no row: the six bins the review lists (SHIFT-015, BEG-040, FOL-003,
PKTX-001, BEG-037, PKRX-069) were settled by the owner's R7 ruling of 2026-12-01 (C.2).


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (2), D2). held.tsv has the fixed path `tools/coverage/held.tsv` and no manifest
pin line (sha256 = the tool constant `HELD_SHA256`); a `pin held` line is INVALID (C.16 round 3).


Answered 2026-12-03 (W6-C3 round 4; review H1 on C.13's WAIT-004 bullet): WAIT-004 is not held. Measured: its
predicate checks T and PS (C.13 round 4), and every current coverage file declares WAIT-004 (`b11_wait.ml` registers
it), so a held row would make every report INVALID, progress views and COV-TESTS included. The table stays without
rows (sha256 unchanged).


## C.23 Calibration (added 2026-12-02, W6-C3; review §3 18)

Tightened 2026-12-02. R6 calibrates one tool: the receipt names it. `DIR/tools/coverage/calibration.tsv` (not
hash-pinned; each row is checked against its receipt): line 1 exactly `tool_sha256<TAB>date<TAB>receipt<TAB>line`;
rows: a 64-hex sha256 of `closure_report.py`, a date, the receipt path relative to `--root`, the line number of its
`R6 RESULT PASS` line. The report prints `CALIBRATION<TAB><receipt>:<line><TAB>match` when a row names the tool's own
sha256, its receipt has exactly the line `R6 RESULT PASS` at that line and a line `R6 TOOL sha256=<own sha256>`;
`CALIBRATION<TAB>none` when no row names it or the file is missing. A malformed table, or a row for the tool's
sha256 whose receipt does not hold those two lines, is INVALID (check `calibration`). Every tool change repeats R6
(a)-(e) on the new sha256; reports of an earlier sha256 are not inherited (design v1 §13).


Tightened 2026-12-02 (W6-C3 round 3; ruling W6-55 (3), G2; item 7). A row counts only if it is anchored to the raw
output of the build-machine R6 run it quotes. Line 1 is now exactly
`tool_sha256<TAB>date<TAB>raw<TAB>raw_sha256<TAB>tool_line<TAB>result_line`; every row: `tool_sha256` and `raw_sha256`
64 lower-case hex, `date` a calendar date, `raw` of the form `docs/plans/<package>/raw/<name>` (C.4's path rule; no
`.` or `..` component), `tool_line` and `result_line` ints with 1 <= tool_line < result_line. Rows of another tool's
sha256 are checked for that form only and are otherwise ignored: their files are not opened (a well-formed row of
another tool never makes a report INVALID; a malformed one does). The row of the tool's own sha256 counts only if:
the file `raw` has sha256 `raw_sha256`; `docs/plans/<package>/bm-runs.txt` has a line with the words `raw/<name>` and
`rc=0`; line `tool_line` of `raw`, after an optional prefix `<word>| ` (a job part's prefix), is exactly
`R6 TOOL sha256=<own sha256>`; line `result_line`, after such a prefix, is exactly `R6 RESULT PASS`, and no other line
is an `R6 RESULT ` line; and `raw` has exactly one line `bm-run: container rc=0 lock_wait_s=<int> wall_s=<int>
image=sha256:<64 hex> name=<name>` (the line `env/remote/bm-run.sh` prints), after `result_line`. Else INVALID
(check `calibration`). The report prints `CALIBRATION<TAB><raw>:<result_line><TAB>match`. Until round 3 a two-line
receipt written under `--root` made any tool calibrated (role 丁's C08).
Limit: the anchor is a committed record, not a signature: a raw output under `docs/plans/<package>/raw/` with a
matching bm-runs.txt line can be written by anyone who can commit; the review of the commit that adds the row is
what checks that the raw is the build machine's. A stage of the tree for the build machine must hold the row's raw
output and bm-runs.txt (C.26).


Tightened 2026-12-03 (W6-C3 round 4; ruling W6-64 X1; review M5; `docs/plans/w6-c3/README.md` section 13). Line 1 is now exactly
`tool_sha256<TAB>date<TAB>raw<TAB>raw_sha256<TAB>staged<TAB>tool_line<TAB>result_line`. `staged` is 40 lower-case hex in
every row, else INVALID `calibration`. The row of the tool's own sha256 counts only if, in addition to round 3:
- X1: `raw` has exactly one line `# staged commit <staged>`; exactly one line of `docs/plans/<package>/bm-runs.txt`
  has the word `raw/<name>`, and that line has the words `rc=0` and `staged=<staged>`; the image of the
  `bm-run: container rc=0` line is an image ID (`PROTOEMU_<NAME>_IMAGE_ID=sha256:<64 hex>`) of `env/versions.env`
  under `--root`.
- M5: `raw` has exactly one line that is, after the part prefix, an `R6 TOOL sha256=` line (line `tool_line`). The
  TOOL and RESULT lines have the same prefix. Between them, with that prefix, there is one line
  `R6 CHECK <c> red=OK green=OK` for each c of `a1 a2 c d1 d2 b e` and no other R6 CHECK line, and exactly one line
  starting `R6 SUMMARY checks=7 red_ok=7 green_ok=7 `.
The R6 runner `docs/plans/w6-c3/r6/r6.py` prints these lines; the wrapper `docs/plans/w6-c3/bmrun4.sh` writes the
staged-commit line and the `staged=` word. `docs/plans/w6-c3/checktables.py ROOT` (needs git in ROOT) also checks
every row: its staged commit is a commit of the repository, and its raw is committed at HEAD with the bytes of
`raw_sha256`, the work tree holding the same bytes. Rows of earlier tools (before round 4) carry the staged commit that
their raw names in its prose header line (`stage root = git archive of HEAD <40 hex>`; section 13 m8); their files are
not opened (round 3), and checktables checks their git part.
Limit (X1): the tool cannot tell a raw written by hand, committed with a matching bm-runs.txt line, a real staged
commit and a real image ID, from the build machine's; the review of the commit that adds the row checks that, as in
round 3. Limit (M5): the R6 lines certify that the stated bad tools of R6 (a)-(e) are red and the real tool green on
run r2's run set with the seeded choices of (b) and (e). R6 (f), META-001 firing, is a predicate-side receipt that
this tool does not read (C.13; C.25 round 4).


Tightened 2026-12-15 (W7-C2 round 5; review-r2 R2-M3, R2-M4; role 丁's R3-G1, R3-G2, R3-G3). Each item is INVALID
`calibration`:
- R3-G1, R3-G2: an R6 RESULT or R6 TOOL line is also a line that, after the part prefix and any characters that are
  not letters or digits, starts with `R6 RESULT ` or `R6 TOOL sha256=` in any case. Lines `result_line` and `tool_line`
  must still be the only ones. Measured: the round-4 raw `docs/plans/w6-c3/raw/r4r6-20261203004452.txt` has the same
  lines under both rules (69 and 29).
- R3-G3: the image is checked as in C.21 round 5.
- R2-M3 (checktables.py): every row's staged commit holds `tools/coverage/closure_report.py` with the row's
  `tool_sha256`. Measured: the four rows of 2026-12-02/03 hold.
- R2-M4 (checktables.py): for the row of the tool's own sha256, the staged commit holds the R6 runner
  `docs/plans/w6-c3/r6/r6.py` and the wrapper `docs/plans/w6-c3/bmrun4.sh`. Their sha256 are those the tool pins in
  the constant `R6_PRODUCERS`: e78e0b2c... and b2f33118... A changed runner or wrapper is a tool change and needs a
  new R6.
- Limit: the tool cannot see git, so R2-M3 and R2-M4 are checked by checktables. C.16 round 5 makes a passing
  checktables run part of an official closure.
Tests: T105 and T106 of `tools/coverage/tests/test_round5.py`; TCheckR5 of `docs/plans/w6-c3/test_checktables.py`.


Tightened 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md` Q4). INVALID `calibration`:
- Q4: between the R6 TOOL line and the R6 RESULT line, a line that holds `R6 CHECK` or `R6 SUMMARY` (R6 and the word
  separated by blanks, whole words, any case, anywhere in the line) must be one of the M5 lines: the TOOL line's part
  prefix, then `R6 CHECK ` or `R6 SUMMARY ` at the start, in upper case. An indented one, one in another case, under
  another part prefix, or after other text (`# R6 CHECK b red=NOT-RED`, `R6| note: R6 CHECK ...`) is refused. Until
  round 6 such a line was ignored (round 4 counted only the exact form; round 5 widened this for RESULT and TOOL only).
- Measured 2026-12-15 on the four calibration raws of 2026-12-02/03: no line between their TOOL and RESULT lines is
  refused (`docs/plans/w7-c2/raw/local/r6-measure-20261215.txt`). The `JOBR2 OK R6: R6 SUMMARY ...` line comes after the
  RESULT line, outside the rule.
Tests: T114 of `tools/coverage/tests/test_round6.py`.


Tightened 2026-12-15 (W7-C2 round 8; rulings W7-238, W7-241; role 丁's G-R12 and I07,
`docs/plans/w7-c2e/README.md` section 4). INVALID `calibration`:
- G-R12: after line `result_line`, no line has a part prefix `<word>| ` and then, after any characters that are not
  letters or digits, the word `R6` in any case. When the RESULT line has no prefix, no later line at all may start that
  way. So `R6| R6 CHECK b red=NOT-RED green=OK` after the RESULT line is refused. Until round 8, Q4 covered only the
  lines between TOOL and RESULT.
- Why not "any further `R6| ` line", as the brief wrote it: every R6 raw the pinned bmrun4.sh and job-r2.sh make has
  `R6| JOBC3-STEP R6 OK ...`, `R6| JOBC3 DONE wall_s=<n>` and `R6| JOBC3 OK` after the RESULT line. Those are job-c3's
  lines under the same prefix. Measured on the four raws of calibration.tsv made through job-r2.sh (r2job3 of
  2026-12-02 to r6r6 of 2026-12-15). With that reading no R6 run could calibrate a tool. The first raw,
  r6-20261202080215.txt (an earlier wrapper, no part prefix), has unprefixed `R6 c-group ...` lines after its RESULT
  line, which this rule refuses; its row is another tool's, whose files are not opened (round 3). The unprefixed `R6 TOOL bad-<name> ... applied` lines that job-r2.sh copies after the RESULT line
  have no prefix and stay admitted. An unprefixed R6 line after a prefixed RESULT line is outside the rule (a limit):
  the M5 lines carry the prefix.
- I07: env/versions.env holds no key twice, as C.21 round 8.
Tests: T121 and T122 of `tools/coverage/tests/test_round8.py`. The lines after RESULT of
`docs/plans/w6-c3/raw/r6r6-20261215130941.txt` are admitted (T121 control).

Tightened 2026-12-15 (W7-C2 round 9; rulings W7-247, W7-260; `docs/plans/w7-c2/DISPATCH-7.md` item 1; review-r8 F-3;
role 丁's blind R26, R28, R29). INVALID `calibration`:
- G-R12 under any prefix. After line `result_line`, no line names `R6 CHECK` or `R6 RESULT`. That is: `R6`, then any
  characters that are not letters or digits (none, blanks, a TAB, `|`), then the whole word `CHECK` or `RESULT`
  (`r6 checks` is not one: test_round5 T105 control), in any case,
  anywhere in the line (tool constant `R6_CR_RE`). The prefix does not matter: `R6|\tR6 CHECK ...`, `R6 | R6 CHECK
  ...`, `R6|R6 CHECK ...` (R28), `  R6| R6 CHECK ...` (R29), `R6.b| R6 CHECK ...`, `R6| late R6 CHECK ...` and an
  unprefixed `R6 CHECK ...` (R26) are refused. Round 8's limit "an unprefixed R6 line after a prefixed RESULT line is
  outside the rule" is closed for CHECK and RESULT lines. The round-8 rule (a prefixed line starting with the word R6)
  still applies too.
- A second RESULT line. No line of the raw other than `result_line` names `R6 RESULT` in that sense (tool constant
  `R6_RESULT_ANY_RE`), before or after it. Round 5 found a RESULT line only at the line start after the part prefix,
  so `R6|\tR6 RESULT FAIL` or `R6 | R6 RESULT FAIL` was not seen.
- Measured 2026-12-15 on the six raws of calibration.tsv: the only lines that name R6 CHECK or R6 RESULT in this sense
  are their M5 lines (the seven CHECK lines and the RESULT line). After RESULT they hold job-c3's `R6| JOBC3-STEP R6 OK
  R6 SUMMARY ...`, `R6| JOBC3 DONE ...`, `R6| JOBC3 OK`, job-r2's `JOBR2 OK R6: ... R6 TOOL sha256=...` and the
  unprefixed `R6 TOOL bad-<name> ... applied` lines; none names CHECK or RESULT, so all stay admitted (T130 controls on
  r8r6 and r6r6).
Tests: T130 of `tools/coverage/tests/test_round9.py`, red first on ca649ed7 (`docs/plans/w7-c2/raw/local/
r9-red-20261215.txt`).

## C.24 Change after the freeze (added 2026-12-02, W6-C3 round 2; ruling W6-42 (2); review §3 16)

Decided by the main session (ruling W6-42 (2) in `docs/plans/2026-11-29-w6-progress.md`, the proposal of
`docs/plans/w6-c3/STATUS.txt` round 1). It applies from the freeze on to this README (C.1-C.25),
`tools/coverage/pred/README.md` (P.1-P.7), `tools/lockstep/README.md` H.8 and `model/bins.txt` section 6; the freeze
record names the commit and each file's sha256.

- A change is a *tightening* only if every input that the frozen text makes INVALID, failing, OPEN, FORMAL-OPEN or
  INCOMPLETE stays at least as bad, and no status or verdict can become better. A tightening is made by the tool's
  role, with a test that is red on the frozen tool, and is recorded as a dated note "Tightened <date>".
- Every other change (a loosening, a correction, a re-reading, a new evidence path, a field newly left unchecked) is
  an owner ruling under design v1 §13 (v1:432: stop, state what and why, name the results it voids, record the
  change, the owner confirms, run again). The ruling names the reports it invalidates.
- Reports and R6 receipts made before a change are not inherited (for the tool: C.23, one calibration per tool
  sha256).



Tightened 2026-12-03 (W6-C3 round 4; review M8). The scope above extends to every text the checks bind: this README
C.1-C.27; `tools/lockstep/README.md` H.5-H.8 (H.7's raw form included); the model-only raw form
(`docs/plans/w6-c3/README.md` section 3); `docs/plans/w4-runset/binstatus.py` check (h);
`docs/plans/w4-runset/covmanifest.py`; `tools/coverage/stage-refs.sh`; `docs/plans/w6-c3/checktables.py`. A change
recorded as a tightening is confirmed as one by a reader who did not write it (the independent review or the main
session) before the freeze record lists it; until then it is a proposed tightening. Who adds rows:
- `cases.tsv`: the tool's role, only with `docs/plans/w6-c3/mktables.py` from committed review records (a changed case
  list is the owner's, R7);
- `reviewed.tsv` and `changes.tsv`: the reviewing role the main session assigns (W6: role 庚), and role 丁 for plant
  records; never the predicate's author or the tool's role;
- `calibration.tsv`: the tool's role, one row per build-machine R6 run of its tool;
- `receipts.tsv`: the role that ran the proof on the build machine, as the main session assigns;
- `props.tsv`, `held.tsv`, `variants.tsv` and `model/bins-reclass.tsv`: only by an owner ruling (each is pinned by a
  tool constant).


Tightened 2026-12-15 (W7-C2 round 5; review-r2 R2-M4). The scope also covers the producers whose lines the anchors
check, each handled as stated:

| producer | what it writes | how round 5 covers it |
|---|---|---|
| `docs/plans/w6-c3/r6/r6.py` | the R6 lines | pinned by the tool constant `R6_PRODUCERS`, checked at the staged commit (C.23 round 5) |
| `docs/plans/w6-c3/bmrun4.sh` | the staged-commit line and the `staged=` word | the same |
| `docs/plans/w6-c3/mktables.py` | cases.tsv rows and `bin_sha256` | its output is recomputed by checktables (C.18 round 5) |
| `test/formal/run_formal.py`, `test/formal/f4_pin.py` (measured 2026-12-15) | the PROOF line | held (C.21 round 5, C.25 round 5) |

Round 5's notes are proposed tightenings until a reader who did not write them confirms them (above). Three of them
change no verdict: the restatement of C.20 (R2-L4), and the citation notes of C.16 and C.27 (R2-L3, R2-L1). For those
three, the reader also says whether they need a ruling as corrections.


Tightened 2026-12-15 (W7-C2 round 8; C.21 round 8). In the round-5 table of producers, the row of
`test/formal/run_formal.py` and `test/formal/f4_pin.py` now reads: pinned by the tool constant `PROOF_PRODUCERS`
(efa553cd..., eb59968e...) and checked at each receipt's staged commit by checktables; their lines are the closed
receipt form of C.21 round 8. `test/formal/jobs.py` is not pinned (C.21 round 8 says why).

Tightened 2026-12-15 (W7-C2 round 9; C.21 round 9). In the round-8 row of the producers, `test/formal/f4_pin.py` is
now pinned at 1151e871... (was eb59968e...), the fix of F-4. run_formal.py stays at efa553cd.... The modules and
drivers that are not pinned are listed in C.21 round 9 (F-1).

## C.25 Open points held at the freeze (added 2026-12-02, W6-C3 round 2; ruling W6-42 (3); review §3 17)

The deferred-bin table (C.22) is empty: the six bins the review named were settled by the owner's R7 ruling of
2026-12-01 (C.2). These points stay open; the freeze record lists each as **held**, with where it goes. None of them
can make a status better before it is settled: each path closes nothing until then.

| point | held because | where it goes |
|---|---|---|
| HIF rows (C.15) | no row is valid before rtl-sim files declare the HIF bins; the raw form of those runs is not fixed | W7-W8 (cocotb host): the rtl-sim producer and the blind check of the list; then a tightening of C.15 or an owner ruling |
| rtl-sim raw form (C.16 rtl-sim rows, C.17; review §3 10, 11) | judge classes, host-error writes and the RESULT line of an rtl-sim run are not fixed, so an official report refuses rtl-sim rows | W7-W8, with the cocotb host; until then no SIM-OUT bin closes in an official report |
| LONG-008 evidence | FORMAL; props.tsv names one property (`t4-lemma-l9`, lemma L9 of the T4 proof); the T7 BOOT tapes its how-reached field also names are test evidence, not a property | the proof list (W7-W8); a second property needs an owner ruling (C.21) |
| exclusion path of a bounded FORMAL bin (C.21; review §3 13) | a bounded proof leaves the bin FORMAL-OPEN and the verdict INCOMPLETE; no status of its own | an owner R7 ruling per bin, when a bounded proof exists |



Added 2026-12-03 (W6-C3 round 4; review L7, M1, M5, M6, H3; ruling W6-64 X1). More held points:

| point | held because | where it goes |
|---|---|---|
| HIF-025, HIF-040..HIF-043 (conditional, bins:216-223) | excluded only if A1 declines O7 (isa 9.14); printed, not applied (C.7) | the owner's ruling at A1, applied as a change of C.7 with its own test |
| INIT-*, FOL-*, SHD-035, INIT-026 (conditional) | closed against the RTL only if A2 (G1) puts INIT and FOLLOW into the RTL (isa 8.11.1); else "model only (INIT/FOLLOW not in RTL)"; printed, not applied | the owner's ruling at A2, applied as a change of C.7 and C.27 with its own test |
| SHD-030, SHD-031 (conditional) | the (E, L) rows follow the values approved at A2 (isa 8.12.4) | the owner's approval at A2, then a change of C.7 |
| CFG-040 reopen condition (EXCL) | "the exclusion reopens if step 4 fires" (bins:213-214); printed text only | an owner R7 ruling when area-ladder step 4 fires |
| several RTL builds per manifest (C.27; review H3 (a)) | one RTL build per manifest, so FIFO-014 and the other `model-only` rows close model-only only | W7-W8 run set with the owner: a manifest with several builds, then a tightening of C.16 and C.27 |
| the commits in the raw output (C.16 round 4; review M1) | the raw names neither the model nor the RTL commit; the Verilator label is a directory name; `run=` is unchecked | W7 run-set runner (a raw header with both commits), then a tightening of C.16 |
| pre-registered run list (C.9 round 4; review M6) | a run left out of the manifest leaves no trace; COMPLETE says nothing of failing runs | W7 run-set runner: 定19's list pinned by the manifest, `failing=<n>` on the CLOSURE line |
| R6 (f), META-001 fires (C.13; review M5 (b)) | a predicate-side receipt that this tool does not read | W7: the receipt of the META-001 batch, read by the calibration check |
| hand-written anchored raws (C.21, C.23 round 4; ruling W6-64 X1) | a committed raw with a matching bm-runs.txt line, a real commit and a real image ID passes | the commit review; a signed build-machine record if the owner wants one |


Added 2026-12-15 (W7-C2 round 5; ruling W7-216; `docs/plans/w7-c2/PLAN.md`). More held points:

| point | held because | where it goes |
|---|---|---|
| the proof-receipt producer (C.21 round 5; review-r2 R2-M4, R2-L7) | run_formal.py and f4_pin.py print PROOF-PROPS lines, which C.21 refuses; their PASS rule and sha256 are not in the contract | a ruling by the owner or main: admit PROOF-PROPS (a loosening) or rename the line; then a tightening that names the producer and pins it at the staged commit (PLAN.md S12-11) |
| case-list record form (C.18 round 5; R2-M5 (b)) | the review records hold no CASES list | role 庚's records written with the REVIEW lines (S12-5): a fixed `CASES` line, then a tightening of C.18 |
| run038 source hash, `--mapping`, `rtl=` without a note (C.16 round 5; R2-L5) | not in the raw output; refusing a header without a note needs the round-4 fixtures rewritten | W7 run-set runner (S12-7), then a tightening of C.16 |
| checktables with every official report (C.16 round 5; R2-L7) | the tool cannot run git on a stage | W7 run-set runner (S12-7): it runs checktables and keeps its output with the report |
| CFG-039's value set (C.27; R2-L2) | variants.tsv rows are the owner's | owner: narrow to `PKT_HW=1\|2\|4` (a tightening), or state why 0, 3, 5 and 6 are limited builds |
| lockstep modules other than the Pred helpers (C.19 round 5; R2-L6) | only pred.ml and pred.mli are hashed | a tightening when a batch's verdict uses another lockstep module, or with the run-set runner's build record |


Added 2026-12-15 (W7-C2 round 6; ruling W7-221; `docs/plans/w7-c2/review-r5.md`). More held points:

| point | held because | where it goes |
|---|---|---|
| CFG-038 (C.27; review-r2 R2-M1, owner item P4 (b)) | Sweep, one case per build, while a coverage file has one build; variants.tsv says `-` `none` | P4 (b), ruling W6-102 (5): an official count from several official reports, each of one build, merged (PLAN.md S12-4); then a tightening of C.16 and C.27 |
| SHD-048, SHD-049 (C.27; review-r2 R2-M1, owner item P4 (b)) | the offline-shadow mode of the model is not a build constant, so no coverage-file header names it; variants.tsv says `-` `none` | P4 (b): a model-side offline-shadow run whose coverage-file header names the mode (PLAN.md S12-4); then a tightening of C.16 and C.27 |
| a condition inside a later cell or in an earlier cell of a case-list review row (C.18 round 6; review-r5 F1) | 51 of the 394 cited lines hold condition words inside later cells that describe the predicate, so a word rule cannot tell a condition on the agreement from them | the fixed `CASES` record line of role 庚 (S12-5, C.25 round 5 row 2): an agreement stated in a fixed form, then a tightening of C.18; until then a person check |


Added 2026-12-15 (W7-C2 round 8; C.21 round 8). The round-5 row "the proof-receipt producer" is settled: the line
is renamed (W7-217), the PASS rule is written, the receipt form is fixed and the producers are pinned. More held
points:

| point | held because | where it goes |
|---|---|---|
| the receipt wrapper on the first build machine | the only official runs (w7f4-r3off, w7zr-off) ran on bm2 under round3.sh, whose kept raws are no receipts (C.21 round 8) | role 壬 or main: a receipt run that stages the producer alone, the wrapper writing only the `# staged commit` line, through env/remote/bm-run.sh; or an owner ruling on bm2's container line (a loosening) |
| free text of VIEW lines and the detail label (C.21 round 8) | the producers print paths, counts and job labels there; matching each VIEW form to the job's view kind needs the job table | a person check of the receipt's commit; a tightening if a VIEW text is found to carry a result |
| props files of a receipt (C.21 round 8) | the PROPS-SHA256 sha256 is not compared with `test/formal/<path>` at the staged commit | a tightening of checktables (it has git) |
| bounded receipts (C.21) | the producers print `bmc<N>`, C.21 asks `depth=N` | none needed while a bounded line closes nothing; an owner ruling with the exclusion path of a bounded FORMAL bin (C.25 row 4) |
| binstatus.py (h) and the receipt form | binstatus keeps the round-5 rules | a tightening of binstatus if a report can reach it without the tool's check |

Added 2026-12-15 (W7-C2 round 9; C.21 and C.23 round 9). Of the round-8 rows:
- "props files of a receipt" is settled: checktables compares each PROPS-SHA256 line with the file at the staged
  commit.
- "binstatus.py (h) and the receipt form" is settled: binstatus calls the tool's form check.
- "free text of VIEW lines and the detail label" is narrowed: failure words (hyphen- and bracket-joined too), the
  PASS line's form and planted views are refused there. What stays held is in the table below.
- "the receipt wrapper on the first build machine" is settled by docs/plans/w7-rc/rcrun.sh (role 壬).

| point | held because | where it goes |
|---|---|---|
| the producer pin proves presence, not execution (C.21 round 9, F-1) | a staged program can import run_formal and print the form's lines without SBY; jobs.py, jobs_*.py, props_freeze.py, f5_run.py, n1_run.py, f2_pin.py, f3_pinrun.py, f3_cert.py and docs/plans/w7-f*/ scripts are not pinned | the person check of the staged commit and its bm-runs.txt line; a signed build-machine record if the owner wants one (C.25 round 4) |
| free text that is neither a result word nor the PASS form (C.21 round 9) | VIEW lines are not matched to the job's view kind, and the detail line's engine is not matched to the row's method | a person check of the receipt's commit; a tightening if such a text is found to carry a result |
| PROPS-SHA256 count (review-r8 5a) | zero PROPS-SHA256 lines are admitted though the producer prints one per props file; the job's props list is in the unpinned job table | a tightening with a pinned job record (the W7 run-set runner) |
| the non-ASCII label of f3r4_pdr_h3_noht (C.21 round 9, F-4 (b)) | the tool reads a receipt as ASCII | the job's owner: an ASCII label (a job-list change, W定6) |

## C.26 Files the tool reads by itself (`--list-refs`; added 2026-12-02, W6-C3 round 3, ruling W6-57)

A stage of the tree made for the build machine (git archive of fixed path lists, `raw/` directories removed) lacked
files the tool reads through its tables: `model/bins-reclass.tsv` (W6-47) and the calibration receipt (W6-57, run
`docs/plans/w6-c4/raw/main-reg2-20261202203327.txt`: COV-TESTS wrong=7, every report INVALID `calibration`).

```
tools/hostguard/hostguard.sh python3 tools/coverage/closure_report.py [--root DIR] [--bins PATH] --list-refs
```

prints one line per file under `--root` that a report reads by itself, whatever its RUN arguments and options:
`REF<TAB><path><TAB>present` or `REF<TAB><path><TAB>MISSING<TAB><why>` (C.4's path rule), then
`REFS<TAB>refs=<n><TAB>present=<p><TAB>missing=<m>`; exit 0 iff m = 0, else 1; any other option or a RUN argument
is a usage error (exit 2). The files: `model/bins.tsv` (without `--bins`), `model/bins-reclass.tsv`,
`tools/coverage/props.tsv`, `tools/coverage/held.tsv`; `tools/coverage/calibration.tsv` and the four pinned tables
when present; the `raw` of the calibration row of the tool's own sha256 and its `docs/plans/<package>/bm-runs.txt`;
every file a row of the pinned tables cites (`review`, `record`, `plant`, `red`, `green`, `check`, hifdiff `raw`, and
`tools/coverage/<batch>`). Not listed: the predicate directory `tools/coverage/pred/` (read whole, C.16, C.19; staged
with `tools/coverage`) and the files a `--receipts` list names (an argument of the run, not of the tree). The tables
are read leniently by their header names; their checks stay the report's.

`tools/coverage/stage-refs.sh STAGE COMMIT [REPO]` is the one way every runner stages them: after its own staging it
copies each listed file missing from STAGE out of `git archive COMMIT`, lists again and fails (exit 1, `STAGE-REFS
MISSING <path> ...`) before the build-machine lock when one is still missing; callers `docs/plans/w6-c4/bmrun.sh`,
`docs/plans/w4-runset/bmrun.sh`, `docs/plans/w6-c3/bmrun3.sh`. `docs/plans/w6-c4/job2.sh` runs `--list-refs` before
its COV and RUNSET parts; a miss makes the part WRONG without running it. Tests:
`tools/coverage/tests/test_listrefs.py` (a stage made as `docs/plans/w6-c4/bmrun.sh` makes it, before and after the
helper).


Tightened 2026-12-03 (W6-C3 round 4; review M7; C.21, C.23, C.27 round 4). The list also holds
`tools/coverage/variants.tsv` (always) and `tools/coverage/receipts.tsv` when present (a pinned table, C.16 round 4),
with every receipt file a row of it names and that file's `docs/plans/<package>/bm-runs.txt`. It holds
`env/versions.env` when the tool's own calibration row or a receipts.tsv row is listed (the anchor reads its image
IDs). The exit codes stay (0 all present, 1 one missing, 2 usage error; no CLOSURE line); C.11 round 4 says how they
relate to a report's. Callers of stage-refs.sh also include `docs/plans/w6-c3/bmrun4.sh` and
`docs/plans/w6-c3/bmrun-c4copy.sh`.


## C.27 VARIANT build table `tools/coverage/variants.tsv` (added 2026-12-03, W6-C3 round 4; review H3)

Added 2026-12-03 (W6-C3 round 4; review H3; `docs/plans/w6-c3/README.md` section 13 m5). By bins:46-50 a VARIANT hit
comes from a run at the bin's non-default build constants, and by bins:223 a VARIANT bin without an RTL build is
reported "model only". Which constants each VARIANT bin needs, and whether an RTL build has them, was written by the
runner (the `variant-model-only` lines, C.16) and checked by nothing. This table holds it.

Path `tools/coverage/variants.tsv`, fixed; its sha256 is the tool constant `VARIANTS_SHA256` (a change is an owner
ruling and a tool change; no manifest pin line). Format as C.4 "Added". Line 1 exactly
`id<TAB>build<TAB>closes<TAB>source`; one row per VARIANT bin of bins.tsv (every VARIANT bin once, no other bin):

| field | content |
|---|---|
| `id` | a VARIANT bin |
| `build` | `NAME=V[\|V...]` joined by `,`: the build constants the bin needs, NAME one of the seven of C.16 (each once), V ints (the file's value must be one of them); or `-`: no build constant decides the bin |
| `closes` | `rtl`: an RTL build has the constants (lockstep files count); `model-only`: no RTL build has them (model-only files count, with the manifest's `variant-model-only` line); `none`: the bin closes in no official report (with `build` `-` only) |
| `source` | free text: the bins.tsv field and the isa 1.10 constants the row comes from |

Check `variants` (C.6), every report, each INVALID: the format; the sha256; an id that is not a VARIANT bin, or twice;
`closes` other than the three words; `build` `-` with `closes` other than `none`, or the reverse; a `build` not of the
form above; a VARIANT bin without a row. The report prints
`PIN<TAB>variants<TAB>tools/coverage/variants.tsv<TAB>sha256=<h><TAB>match|MISMATCH`.

Counting (official reports; C.5, C.16): a hit of a VARIANT bin counts only if (a) the row says `closes rtl` and the file
is a lockstep file, or the row says `closes model-only`, the file is a model-only file and the manifest has the bin's
`variant-model-only` line; and (b) for each NAME of the row's `build`, the file's `build` line of that NAME holds one
of the row's values. Else the hit is uncounted, `passing:not-taken`. A `variant-model-only` line of a bin whose row does
not say `closes model-only` is INVALID `manifest` (C.16 round 4). A progress view (no manifest) counts VARIANT hits as
C.5 says; its statuses are not closure statuses (C.16).

The rows at creation come from bins.tsv's how-reached fields and isa 1.10. The RTL build is the W4-W5 build of H.8.3:
FIFO_DEPTH 8, PKT_HW 0b111, LATCH_PRESENT 1, SHD_PRESENT 0b001, INIT_RTL 1, FOLLOW_RTL 0, REC_DEPTH_LOG2 9. Rows:
FIFO-014 `FIFO_DEPTH=6` model-only; CFG-031 `PKT_HW=1|2|4` model-only; CFG-032 `FOLLOW_RTL=0` rtl; CFG-033
`SHD_PRESENT=0,LATCH_PRESENT=0` model-only; CFG-034 `SHD_PRESENT=7` model-only; CFG-035 `INIT_RTL=0` model-only;
CFG-039 `PKT_HW=0|1|2|3|4|5|6` model-only; CFG-038, SHD-048 and SHD-049 `-` none.

Limits. (1) One RTL build per manifest (C.16): FIFO-014's how-reached field names an RTL build at FIFO_DEPTH 6 (review
H3 (a)); until a manifest admits several builds it closes model-only (C.25 round 4: W7-W8 run set with the owner).
(2) CFG-038 (one case per build, while a coverage file has one build) and SHD-048, SHD-049 (the offline-shadow mode
is not a build constant) close in no official report until a ruling gives them a path (C.25). (3) The table says
which builds count; whether the predicate tests the constant is the predicate's review (C.19).
Tests: T83 and T80 of `tools/coverage/tests/test_round4.py`, red first on the tool 5fb90dac.


Noted 2026-12-15 (W7-C2 round 5; review-r2 R2-L1, R2-L2, R2-L3). Text only: no verdict changes.
1. The rows were derived by the tool's role in round 4. The owner confirmed them as P4 (a) on 2026-12-06: ruling
   W6-102 (5), as quoted by `docs/plans/w7-understand/m2-functional.md:324`. CFG-038, SHD-048 and SHD-049 wait for
   P4 (b) (C.25). A change of a row is an owner ruling and a tool change (`VARIANTS_SHA256`), with a new R6 (C.23).
2. "The W4-W5 build of H.8.3" above means the build values of `tools/lockstep/README.md` H.2 (定3). They are now the
   tool constant `RTL_BUILD` (C.16 round 5).
3. R2-L2, CFG-039's value set, is held for the owner (C.25 round 5).


Tightened 2026-12-15 (W7-C2 round 6; owner ruling W7-218 on Q30 (a); review-r2 R2-L2). Row CFG-039 (line 9) changes
from `PKT_HW=0|1|2|3|4|5|6` to `PKT_HW=1|2|4`: isa.md:602 (area-ladder step 2) limits PKT_HW to "the one bit of the
core the build names", as row CFG-031 already says. A model-only hit of CFG-039 from a build at PKT_HW 0, 3, 5 or 6
is now uncounted (`passing:not-taken`); 1, 2 and 4 count as before. `VARIANTS_SHA256` changes from 18450bd9... to
1029167b... (a tool change: the R6 of C.23 is due for the new tool). This settles the C.25 round-5 row "CFG-039's value
set".
Tests: T115 of `tools/coverage/tests/test_round6.py`.


Noted 2026-12-15 (W7-C2 round 8; role 丁's V08, `docs/plans/w7-c2e/README.md` section 4). Text only: no verdict
changes. Counting (b) above compares build values as written. A hit counts only if the file's `build` line of that
NAME has a VALUE that is an int as C.3 defines it (decimal, no leading zero), and that int is one of the row's values.
A file's `build PKT_HW 0x4` (C.3 admits any word as VALUE) or `04` does not count for `PKT_HW=1|2|4`
(`passing:not-taken`). Measured: `variant_counts` (`is_int`), and role 丁's blind run (V08 on reading B, CFG-031 and
CFG-039 OPEN). C.16 round 5's "as ints" is about the manifest and the raw header, not this count.
