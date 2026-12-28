# Running the demonstrations

One command runs the three Ditto demonstrations and the checks that must fail: [time travel](demo-time-travel.md),
[record once, decode many](demo-decode-many.md) and [someone else's defect](demo-shadow-defect.md).

## What you need

- Docker and a clone of this repository.
- The HDL image, built once from `env/hdl`.
- An Intel or AMD Linux machine like that of the recorded job: 4 CPU threads and 8 GB of memory.
- 20 GB of free disk; building the image used 15 GB.

## The image

From the root of the clone:

```
set -a && . env/versions.env && set +a
docker build \
--build-arg OCAML_OPAM_IMAGE --build-arg UV_IMAGE --build-arg OPAM_BIN \
--build-arg OPAM_REPO_COMMIT --build-arg OPAM_REPO_SHA256 \
--build-arg OSS_CAD_SUITE_DATE --build-arg OSS_CAD_SUITE_URL --build-arg OSS_CAD_SUITE_SHA256 \
--build-arg IVERILOG_DEB_URL --build-arg IVERILOG_DEB_SHA256 --build-arg TT_IVERILOG_VERSION \
--build-arg PYTHON_VERSION --build-arg COCOTB_VERSION --build-arg PYTEST_VERSION \
--build-arg PY_EXCLUDE_NEWER --build-arg VERILATOR_MIN \
-t protoemu-hdl env/hdl
docker run --rm protoemu-hdl bash /opt/protoemu/selfcheck.sh
```

The first line exports the version pins of `env/versions.env`, from which each `--build-arg` takes its value (a
plain `docker build env/hdl` stops). The build downloads from the network, checking the simulator, the tool suite and
the OCaml packages against pinned checksums; on the project's build machine it took 1,229 seconds, about 20 minutes. The last line, the
image's self-check, ends with `SELFCHECK PASS`.

## The one command

From the root of the clone:

```
docker run --rm --network none -v "$PWD":/src:ro -w /src protoemu-hdl \
bash docs/plans/w11/ditto/run-demos.sh --no-page-checks all
```

The option is needed: the page checks need the recorded outputs, which are kept in the development repository. Without it the command is refused or ends red.

The clone is mounted read-only. The script copies what it needs into the container's scratch directory, builds
the tools there and runs; it writes nothing into the clone. On 2026-12-25 both blocks ran as printed on a fresh GitHub
Actions machine, from a clone of another user than the image's: all three demonstrations passed, in 314 seconds.

What to run:

- `all` runs `d1` (time travel), `d3` (record once, decode many) and `b7` (someone else's defect).
- `short` runs `d1` and `d3`. They replay committed recordings and start no RTL simulator.
- `b7` makes two new chip runs in the RTL simulator. It is red when the clone's firmware does not build to the
  recorded program image, to which its page's numbers belong.
- `--no-red` leaves out the three checks of `d1` that must fail; `--no-page-checks` leaves out the page checks;
  `--out DIR` keeps the outputs in `DIR`, which must be writable in the container.

It prints a line per step, one per demonstration and a last line, and succeeds only if every demonstration passes.
In the recorded job of this form, `w11b9-pubform-20261224054140`, each demonstration's line said
`page=skipped` and the last line was
`DEMOS SUMMARY demos=3 pass=3 fail=0 red_checks=run page_checks=skipped seconds=701 verdict=PASS`.

With the page checks, in the development repository, the recorded job `w11b9-rec5-20261223070510` printed:

```
DEMO d1 run=ok red=3/3 page=ok seconds=533 verdict=PASS
DEMO d3 run=ok red=in-run page=ok seconds=133 verdict=PASS
DEMO b7 run=ok red=in-run page=ok seconds=148 verdict=PASS
DEMOS SUMMARY demos=3 pass=3 fail=0 red_checks=run page_checks=run seconds=816 verdict=PASS
```

`run` is the page's own script; `red` counts the checks that must fail and did (`d3` and `b7` make theirs inside
the run); `page` is the page's checker.

## How long it takes

In that job, beside other jobs:

- `d1`: 533 seconds (the run 153, its three red checks 120, 125 and 132, the page check 3).
- `d3`: 133 seconds (the run 128, the page check 5).
- `b7`: 148 seconds (the run 142, the page check 6).
- `all`: 816 seconds, about 14 minutes. `short`: 666 seconds, and 289 with `--no-red`.

## If it fails

- `run-demos: dune ... is not on PATH`: the command was not started inside the image.
- A line `DEMO <name> ... verdict=FAIL`: the line `DEMO <name> step ...` above it quotes the last line of the
  step that failed.

## Limits of the page checks

Testers who had not seen the checkers attacked them in three rounds. Of the wrong cases, 27 of 179, then
19 of 261, then 2 of 308 passed, not counting 11 open probes with exchanged labels, commands or links, of
which 9 passed; of the right ones, 5 of 63, then 4 of 132, then 9 of 174 were called wrong.

The two of the third round were on the checkers new in it; the eight older scripts were red on 130 of 130. One, two commands
exchanged on the overview, still passes. The other, an unbound run name on this page, is bound since; that
binding was not blind-tested.

The checks are lexical: they do not check labels, which command or link stands
where, or wording that carries no number; a checker started alone, outside the one command, can end with a
misleading message.

At final verification two readers who had not seen the checkers held the five Ditto pages to the recorded files: they
found 12 of 12 planted errors and 3 real ones, now corrected.

## Where the recorded runs are

The recorded outputs are kept in the development repository and can be shown on request.

- Time travel: `d1-j4`.
- Record once, decode many: `w11d3-g1-20261222130002`; its N rows and R4 to R6 are the job
  `w11b4-r1-20261222155255`.
- Someone else's defect: the first shadow runs are `w11b7s2-a1-20261222170351` and the repeat its table is from
  is `w11b7s2-a3-20261222172435`.
- This page: `w11b9-rec5-20261223070510`.
