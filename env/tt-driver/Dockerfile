# Driver image for the Tiny Tapeout CMOS5L flow, mirroring the official GitHub Actions
# (ubuntu-24.04 runner + setup-python 3.11 + pip librelane + tt-support-tools requirements + iverilog 13.0).
# LibreLane itself runs in its own official image, launched through the mounted docker socket
# (tt_tool.py --harden uses `python -m librelane --dockerized`), so host paths must be mounted
# at identical paths inside this container.
ARG UBUNTU_IMAGE
ARG UV_IMAGE
FROM ${UV_IMAGE} AS uvsrc
FROM ${UBUNTU_IMAGE}

ARG PYTHON_VERSION
ARG LIBRELANE_VERSION
ARG TT_SUPPORT_TOOLS_REF
ARG IVERILOG_DEB_URL

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl wget git jq make xz-utils docker.io librsvg2-bin pngquant \
 && rm -rf /var/lib/apt/lists/*

# iverilog: the exact build the official gl_test job installs. Its vvp links libreadline.so.8
# but the .deb does not declare it (the GitHub ubuntu-24.04 runner has it preinstalled), so add it.
RUN wget -q -O /tmp/iverilog.deb "${IVERILOG_DEB_URL}" \
 && apt-get update && apt-get install -y /tmp/iverilog.deb libreadline8t64 \
 && rm /tmp/iverilog.deb && rm -rf /var/lib/apt/lists/*

# Python 3.11 via uv (the runner image uses setup-python 3.11; Ubuntu 24.04 ships 3.12)
COPY --from=uvsrc /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --python "${PYTHON_VERSION}" /opt/venv
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH

RUN uv pip install --no-cache "librelane==${LIBRELANE_VERSION}"
RUN curl -sfL "https://raw.githubusercontent.com/TinyTapeout/tt-support-tools/${TT_SUPPORT_TOOLS_REF}/requirements.txt" -o /tmp/tt-req.txt \
 && uv pip install --no-cache -r /tmp/tt-req.txt \
 && rm /tmp/tt-req.txt
# template test/requirements.txt (cocotb for RTL and gate-level tests)
RUN uv pip install --no-cache "pytest==8.4.2" "cocotb==2.0.1"

# tt_tool.py uses git on bind-mounted checkouts owned by another uid
RUN git config --system --add safe.directory '*'
