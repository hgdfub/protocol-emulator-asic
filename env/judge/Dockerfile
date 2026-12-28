# protoemu-judge: the third-party judges as one layer on the pinned HDL image (W3 plan 定 4, WP5b-0c/WP5b-1;
# w2-plan:174). Build only with env/remote/bm-build.sh, which checks the base image ID first (default
# PROTOEMU_HDL_IMAGE_ID of env/versions.env) and re-uploads env/ with sha256 checks.
# Pins: docs/plans/2026-09-29-p0-4-judge-deps-receipt.md section 1 (verified 2026-09-29). The install line is the
# one that receipt ran (judge-deps/probe/in-container.sh:9): the HDL image's Python is a uv venv at /opt/venv
# with no pip module, so packages go in with `uv pip`, cocotb held at the image's 2.0.1. Registry packages are
# resolved as of PY_EXCLUDE_NEWER (the HDL image's cut-off) so a rebuild resolves the same set.
# ValentyUSB and cocotbext-i2c are not in the image: they are vendored in the repository and reach the
# container through the bm-run source mount (WP5b-1; W3-P).
# The freeze of the venv and the sigrok version lines are written into the image for the receipt.
FROM protoemu-hdl:w1-locked
USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends sigrok-cli=0.7.2-1build2 libsigrokdecode4=0.5.3-4build3 \
 && rm -rf /var/lib/apt/lists/* \
 && sigrok-cli -V > /opt/protoemu/judge-sigrok-version.txt 2>&1
RUN VIRTUAL_ENV=/opt/venv uv pip install --no-cache --exclude-newer 2026-09-28T00:00:00Z \
      "cocotb==2.0.1" "cocotbext-uart==0.1.4" \
      "cocotbext-spi @ git+https://github.com/schang412/cocotbext-spi@67857d0c7b9ea854467b57269becb9b221d9986e" \
 && VIRTUAL_ENV=/opt/venv uv pip freeze > /opt/protoemu/judge-python-freeze.txt \
 && grep -qx 'cocotb==2.0.1' /opt/protoemu/judge-python-freeze.txt
# back to the HDL image's user and working directory, so bm-run containers behave as with protoemu-hdl
USER opam
WORKDIR /home/opam
