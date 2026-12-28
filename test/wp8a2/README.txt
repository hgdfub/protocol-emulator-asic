test/wp8a2 - WP8a protocol rows: the WP8b matrix runs through tools/ditto record and replay
==============================================================================================

Plan: docs/plans/2026-11-14-w3-plan.md row WP8a (its UART/SPI/I2C rows waited for fw/); method as
docs/plans/w3-wp8a-tdd/README.md and tools/ditto/README.txt. Receipts: docs/plans/w3-wp8a-tdd/protocols-*.txt and
docs/plans/2026-11-15-w3-wp8a-protocols-receipt.md.

  ditto_protocols.py  every run directory of the three matrix harnesses (test/proto_model run_matrix.py, run_spi.py,
                      run_i2c.py) -> its final model script -> tools/ditto/runs.py one() unchanged (record with OP
                      respacing gap 72, encode --chain 4,1, check, replay --ref, encode --chain 4,2) -> table and
                      per-protocol summary; tests/test_ditto_protocols.py, tests/mutate.py, tests/stubs/
  run_bm.sh           in-container entry: unit, the three matrices on fw/uart, fw/spi, fw/i2c, the ditto runs

Build machine (env/remote/bm-run.sh, image protoemu-judge:w3): stage as in run_bm.sh's header, then
  bash test/wp8a2/run_bm.sh <commit>          (fetch out/)
tools/ditto, fw, the model and the judges are used unchanged.
