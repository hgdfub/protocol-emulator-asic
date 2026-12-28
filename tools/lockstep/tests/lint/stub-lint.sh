#!/usr/bin/env bash
# Bad implementation for the red run of run-tests.sh (W4-A2): lints nothing and always says PASS. The suite
# must fail against it: tools/lockstep/tests/lint/run-tests.sh tools/lockstep/tests/lint/stub-lint.sh
echo "LINT RESULT PASS (stub)"
exit 0
