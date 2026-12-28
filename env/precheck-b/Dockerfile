# Path-B Tiny Tapeout precheck (W6-H part 3, role 辛, 2026-12-06; MAIN-NOTE-20261206b, ruling W6-111): the precheck as
# the custom-GDS route runs it on GitHub, to judge the A3 GDS on the build machine. It reproduces
#   - tt-gds-action c3bc88b5 (tag ttihp27a at 2026-12-06T10:30:54Z):
#       custom_gds/action.yml:69-75  KLayout 0.30.12 deb built for the runner's Ubuntu (strm2oas, used at 77-87);
#       precheck/action.yml:22-27    tt-support-tools `main` (53ac72e4 at 2026-12-06T10:30:54Z);
#       precheck/action.yml:58-67    Python 3.11 (setup-python) and pip install precheck/requirements.txt;
#       precheck/action.yml:69-74    TinyTapeout/ciel-action@v1 (7ac3e42c: pip3 install ciel==3.2.0, then
#                                    `ciel enable --pdk ihp-sg13cmos5l e73adb40...`, PDK_ROOT=/home/runner/pdk, 40-56);
#       precheck/action.yml:76-85    Nix by rikhuijzer/cache-install c46c673b (installer nix-2.19.1; daemon there,
#                                    single-user here as in env/precheck), then nix-build in tt/precheck;
#   - the runner image ubuntu-26.04 (ttihp-analog-template gds.yaml runs-on) as the base ubuntu:26.04, by digest.
# Every pin is in this file: env/versions.env is neither read nor changed, env/precheck/ is untouched. Pre-built here so
# the runs work with --network none: the PDK, the Nix shell (tarball-ttl raised so fetchTarball's cache stays valid) and
# yowasp-yosys's compiled WebAssembly. The run itself (docs/plans/w6-h/p3/pcb-job.sh) copies /opt/tt into the workspace
# as actions/checkout would, writes tt_submission as custom_gds does, and runs
#   cd tt/precheck && nix-shell --run "python precheck.py --gds <ws>/tt_submission/*.gds* --tech ihp-sg13cmos5l"
# with PDK=ihp-sg13cmos5l PDK_ROOT=/home/runner/pdk (precheck/action.yml:87-90).
# Build (W6-H part 3): env/remote/bm-build.sh --context env/precheck-b --tag protoemu-precheck-b:w6h3
#   --base-image ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd --pull-base
#   --expect-base-id sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd
FROM ghcr.io/astral-sh/uv:0.8@sha256:1d31be550ff927957472b2a491dc3de1ea9b5c2d319a9cea5b6a48021e2990a6 AS uvsrc
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

ARG KLAYOUT_DEB=klayout_0.30.12-1_ubuntu26.04_amd64.deb
ARG KLAYOUT_DEB_SHA256=df641443323a456ddbd9bb3fd22255d77a55a1a57489a3e6401609b7b8ad2fbb
ARG TT_SUPPORT_TOOLS_SHA=53ac72e47ea11d042505263ca35e0a7683d12a86
ARG CIEL_VERSION=3.2.0
ARG PDK_VERSION=e73adb4045731ddec21634146d536380057f6a26
ARG NIX_INSTALL_URL=https://releases.nixos.org/nix/nix-2.19.1/install

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl wget xz-utils zstd git jq sudo gzip \
 && rm -rf /var/lib/apt/lists/*

# custom_gds/action.yml:69-75 (the deb's sha256 is the release asset digest of TinyTapeout/klayout v0.30.12)
RUN . /etc/os-release && [ "$VERSION_ID" = 26.04 ] \
 && wget -q "https://github.com/TinyTapeout/klayout/releases/download/v0.30.12/${KLAYOUT_DEB}" -O "/tmp/${KLAYOUT_DEB}" \
 && echo "${KLAYOUT_DEB_SHA256}  /tmp/${KLAYOUT_DEB}" | sha256sum -c - \
 && apt-get update && apt-get install -y "/tmp/${KLAYOUT_DEB}" \
 && rm -rf /var/lib/apt/lists/* "/tmp/${KLAYOUT_DEB}" && command -v strm2oas

COPY --from=uvsrc /uv /usr/local/bin/uv
# the runner user (uid 1000); ubuntu:26.04 ships a user "ubuntu" with uid 1000, remove it first
RUN (userdel -r ubuntu || true) && useradd -m -u 1000 -s /bin/bash runner \
 && mkdir -m 0755 /nix && chown runner /nix && mkdir -p /opt/tt && chown runner /opt/tt

# precheck/action.yml:58-62
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --seed --python 3.11 /opt/venv && /opt/venv/bin/python --version

# precheck/action.yml:22-27 (checkout of the SHA `main` had at 2026-12-06T10:30:54Z)
USER runner
RUN cd /opt/tt && git init -q . \
 && git fetch -q --depth 1 https://github.com/TinyTapeout/tt-support-tools.git "${TT_SUPPORT_TOOLS_SHA}" \
 && git checkout -q FETCH_HEAD && [ "$(git rev-parse HEAD)" = "${TT_SUPPORT_TOOLS_SHA}" ]

# precheck/action.yml:64-67, then ciel-action action.yml:35 (same pip, as on the runner)
USER root
RUN /opt/venv/bin/pip install --no-cache-dir -r /opt/tt/precheck/requirements.txt \
 && /opt/venv/bin/pip install --no-cache-dir "ciel==${CIEL_VERSION}" \
 && /opt/venv/bin/pip freeze > /opt/pip-freeze.txt

USER runner
ENV USER=runner HOME=/home/runner PATH=/home/runner/.nix-profile/bin:/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
# ciel-action action.yml:36
RUN PDK_ROOT=/home/runner/pdk ciel enable --pdk ihp-sg13cmos5l "${PDK_VERSION}" \
 && ls -la /home/runner/pdk && du -sh /home/runner/pdk

# rikhuijzer/cache-install c46c673b action.yml:21-23 (installer URL), then precheck/action.yml:82-85
RUN curl -sfL "${NIX_INSTALL_URL}" -o /tmp/nix-install && sh /tmp/nix-install --no-daemon && rm /tmp/nix-install \
 && mkdir -p /home/runner/.config/nix && echo 'tarball-ttl = 2147483647' >> /home/runner/.config/nix/nix.conf
RUN cd /opt/tt/precheck && nix-build \
 && nix-shell --run 'command -v python klayout magic; klayout -v; magic --version' \
 && du -sh /nix

# yowasp-yosys (precheck.py "Verilog syntax check") compiles its WebAssembly on first use
RUN yowasp-yosys -V && git config --global --add safe.directory '*'
WORKDIR /home/runner
