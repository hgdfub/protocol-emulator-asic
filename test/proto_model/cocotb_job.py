"""Run one cocotb module of test/proto_model on the two-line wired-AND bus probe/judges/i2c-defect/i2c_bus.v
(cocotb 2.0.1 + TT iverilog of protoemu-judge:w3; the image only). The module reads its job from the JSON file
named by $PM_JOB and writes its result JSON to job["out"].

run(module, job, work_dir) -> result dict. A Makefile is written into work_dir (scratch, not the repository): it
names the bus as the HDL top, the module, and a PYTHONPATH with test/proto_model, the vendored cocotbext-i2c and
probe/judges/i2c-defect (Table10I2cMaster). Raises CocotbError when make fails, a test fails, or no result.
"""
import json
import pathlib
import re
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
BUS = REPO / "probe" / "judges" / "i2c-defect" / "i2c_bus.v"


class CocotbError(RuntimeError):
    pass


MAKEFILE = """# written by test/proto_model/cocotb_job.py
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
VERILOG_SOURCES = {bus}
TOPLEVEL = i2c_bus
COCOTB_TEST_MODULES = {module}
export PYTHONPATH := {here}:{repo}/test/vendor/cocotbext-i2c:{repo}/probe/judges/i2c-defect:$(PYTHONPATH)
export PM_JOB := {job}
include $(shell cocotb-config --makefiles)/Makefile.sim
"""


def run(module, job, work_dir):
    work = pathlib.Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    out = work / "result.json"
    if out.exists():
        out.unlink()
    job = dict(job, out=str(out))
    jp = work / "job.json"
    jp.write_text(json.dumps(job))
    (work / "Makefile").write_text(MAKEFILE.format(bus=BUS, module=module, here=HERE, repo=REPO, job=jp))
    p = subprocess.run(["make", "-s"], cwd=work, capture_output=True, text=True)
    log = p.stdout + p.stderr
    (work / "make.log").write_text(log)
    m = re.search(r"TESTS=(\d+) PASS=(\d+) FAIL=(\d+)", log)
    if p.returncode != 0 or not m or m.group(3) != "0" or not out.exists():
        tail = "\n".join(log.splitlines()[-25:])
        raise CocotbError(f"cocotb {module} in {work}: rc={p.returncode} {m.group(0) if m else 'no TESTS line'}\n{tail}")
    return json.loads(out.read_text())
