#!/bin/bash
# In-container entry of the WP8a protocol rows (run through env/remote/bm-run.sh, image protoemu-judge:w3) from a tree
# staged with
#   git archive <commit> dune-project model/dune-project model/src tools/modelrun tools/asm hw/isa tools/count \
#     test/judges test/proto_model test/vendor/cocotbext-i2c probe/judges/i2c-defect fw/uart fw/spi fw/i2c fw/host \
#     tools/ditto test/wp8a2
# usage: bash test/wp8a2/run_bm.sh COMMIT
# 1 unit: the helper tests and their mutants; 2 the three WP8b matrices (test/proto_model/run_bm.sh, every run judged
# as in WP8b; their run directories hold each run's final model script); 3 every run through tools/ditto record and
# replay (test/wp8a2/ditto_protocols.py). big/ is not fetched; out/ holds the tables, runs.json and per-run ditto logs.
set -u
commit=$1
TS() { date -u '+utc %Y-%m-%d %H:%M:%S'; }
export PYTHONDONTWRITEBYTECODE=1 DITTO_COMMIT=$commit
F='Cache directories|disabling|^cache$|Hint: Make sure|can be created'
mkdir -p big out
echo "commit $commit (tree staged by git archive)"
echo "== start $(TS)"
dune build tools/asm/pasm.exe tools/modelrun/modelrun_cli.exe tools/ditto/ditto_cli.exe 2>&1 | grep -v -E "$F"
echo "dune exit=${PIPESTATUS[0]}"
rc=0
echo "== unit ($(TS))"
python3 -B test/wp8a2/tests/test_ditto_protocols.py 2>&1 | tail -3; r=${PIPESTATUS[0]}; echo "test_ditto_protocols rc=$r"; [ $r = 0 ] || rc=1
python3 -B test/wp8a2/tests/mutate.py; r=$?; echo "mutate rc=$r"; [ $r = 0 ] || rc=1
echo "== matrices ($(TS))"
bash test/proto_model/run_bm.sh "$commit" big/m big/mout matrix fw/uart/uart_tx.s fw/uart/uart_rx.s uart \
  spimatrix fw/spi/spi_master.s spi i2cmatrix fw/i2c/i2c_master.s fw/i2c/i2c_slave.s i2c > big/matrices.log 2>&1; r=$?
grep -E "^== |^runs:|per case:|^firmware|rc=" big/matrices.log; echo "matrices rc=$r"; [ $r = 0 ] || rc=1
cp big/matrices.log out/ 2>/dev/null
echo "== ditto ($(TS))"
python3 -B test/wp8a2/ditto_protocols.py --runs big/m/uart big/m/spi big/m/i2c --out big/ditto > big/ditto.log 2>&1; r=$?
grep -v -E "^(UART|SPI|I2C) " big/ditto.log | tail -n 30; echo "ditto_protocols rc=$r"; [ $r = 0 ] || rc=1
cp big/ditto.log out/; mkdir -p out/ditto; cp big/ditto/table.txt big/ditto/runs.json big/ditto/registry.txt out/ditto/ 2>/dev/null
for p in UART SPI I2C; do
  for d in big/ditto/$p/*/; do n=$(basename "$d"); mkdir -p "out/ditto/$p/$n"; cp "$d"log.txt "$d"stats41.json "$d"stats42.json "out/ditto/$p/$n/" 2>/dev/null; done
done
echo "== end $(TS) rc=$rc"
exit $rc
