# protoemu-hdl: Hardcaml (OCaml) + formal/simulation tools for protoemu (design v1 section 10).
#   OCaml 5.3.0 switch built from opam-repository pinned to one commit (tarball, sha256 checked):
#     hardcaml v0.17.1, ppx_hardcaml v0.17.1, hardcaml_waveterm v0.17.0, ppx_expect, dune
#     -> lock/protoemu-hdl.opam(.locked); see the recipe receipt for how the lock is produced
#   YosysHQ OSS CAD Suite, one dated release (sha256 checked): yosys, sby, eqy, solvers, verilator
#   Tiny Tapeout iverilog 13.0 .deb (same build as the official test/gl_test jobs), placed
#     before OSS CAD Suite on PATH
#   Python 3.11 venv (uv): cocotb + pytest at the Tiny Tapeout template versions
# Build context: env/hdl. All pins come from env/versions.env as --build-arg (see receipt).
ARG OCAML_OPAM_IMAGE
ARG UV_IMAGE
FROM ${UV_IMAGE} AS uvsrc
FROM ${OCAML_OPAM_IMAGE}

ARG OPAM_BIN
ARG OPAM_REPO_COMMIT
ARG OPAM_REPO_SHA256
ARG OSS_CAD_SUITE_DATE
ARG OSS_CAD_SUITE_URL
ARG OSS_CAD_SUITE_SHA256
ARG IVERILOG_DEB_URL
ARG IVERILOG_DEB_SHA256
ARG TT_IVERILOG_VERSION
ARG PYTHON_VERSION
ARG COCOTB_VERSION
ARG PYTEST_VERSION
ARG PY_EXCLUDE_NEWER
ARG VERILATOR_MIN

USER root
# every pin must be passed (an empty ARG would silently weaken a check below)
RUN : "${OPAM_BIN:?}" "${OPAM_REPO_COMMIT:?}" "${OPAM_REPO_SHA256:?}" "${OSS_CAD_SUITE_DATE:?}" \
      "${OSS_CAD_SUITE_URL:?}" "${OSS_CAD_SUITE_SHA256:?}" "${IVERILOG_DEB_URL:?}" \
      "${IVERILOG_DEB_SHA256:?}" "${TT_IVERILOG_VERSION:?}" "${PYTHON_VERSION:?}" \
      "${COCOTB_VERSION:?}" "${PYTEST_VERSION:?}" "${PY_EXCLUDE_NEWER:?}" "${VERILATOR_MIN:?}"
ENV DEBIAN_FRONTEND=noninteractive
# build deps of the opam packages (conf-gmp, conf-gmp-powm-sec, conf-zlib, conf-pkg-config
# -> libgmp-dev, zlib1g-dev, pkg-config on ubuntu) installed up front instead of via opam depext
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl xz-utils git make patch perl pkg-config libgmp-dev zlib1g-dev \
 && rm -rf /var/lib/apt/lists/*

# opam client: the base image ships several; /usr/bin/opam is 2.1 there, older than the
# versions opam-repository's `repo` file recommends, so select one explicitly
RUN test -x "/usr/bin/${OPAM_BIN}" && ln -sf "/usr/bin/${OPAM_BIN}" /usr/bin/opam && opam --version

# Tiny Tapeout iverilog 13.0 (its vvp links libreadline.so.8 without declaring it; see P0 receipt)
RUN curl -sfL -o /tmp/iverilog.deb "${IVERILOG_DEB_URL}" \
 && echo "${IVERILOG_DEB_SHA256}  /tmp/iverilog.deb" | sha256sum -c - \
 && pkg=$(dpkg-deb -f /tmp/iverilog.deb Package) \
 && apt-get update && apt-get install -y /tmp/iverilog.deb libreadline8t64 \
 && rm /tmp/iverilog.deb && rm -rf /var/lib/apt/lists/* \
 && mkdir -p /opt/tt-iverilog/bin \
 && for t in iverilog vvp iverilog-vpi; do \
      p=$(dpkg -L "$pkg" | grep -E "/bin/${t}\$" | head -n 1); \
      test -n "$p" || { echo "no $t in $pkg" >&2; exit 1; }; \
      ln -s "$p" "/opt/tt-iverilog/bin/$t"; \
    done \
 && for b in /opt/tt-iverilog/bin/iverilog /opt/tt-iverilog/bin/vvp; do \
      if ldd "$(readlink -f "$b")" | grep "not found"; then exit 1; fi; \
    done \
 && /opt/tt-iverilog/bin/iverilog -V 2>&1 | head -n 1 | grep -F "version ${TT_IVERILOG_VERSION} "

# OSS CAD Suite (dated release; tarball sha256 = the GitHub release asset digest)
RUN curl -sfL -o /tmp/ocs.tgz "${OSS_CAD_SUITE_URL}" \
 && echo "${OSS_CAD_SUITE_SHA256}  /tmp/ocs.tgz" | sha256sum -c - \
 && tar xzf /tmp/ocs.tgz -C /opt && rm /tmp/ocs.tgz \
 && test "$(cat /opt/oss-cad-suite/VERSION)" = "${OSS_CAD_SUITE_DATE}"

# Python 3.11 venv for cocotb/pytest (the Tiny Tapeout template pins; transitive deps resolved
# as of PY_EXCLUDE_NEWER so a rebuild resolves the same set; the freeze is recorded)
COPY --from=uvsrc /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN mkdir -p /opt/protoemu \
 && uv venv --python "${PYTHON_VERSION}" /opt/venv \
 && VIRTUAL_ENV=/opt/venv uv pip install --no-cache --exclude-newer "${PY_EXCLUDE_NEWER}" \
      "cocotb==${COCOTB_VERSION}" "pytest==${PYTEST_VERSION}" \
 && VIRTUAL_ENV=/opt/venv uv pip freeze > /opt/protoemu/python-freeze.txt \
 && chown -R opam:opam /opt/protoemu

# bind-mounted checkouts are owned by another uid
RUN git config --system --add safe.directory '*'

# ---- OCaml, as the unprivileged user of the base image (uid 1000 "opam"; the base image
# already removed ubuntu:24.04's default uid-1000 user "ubuntu") ----
USER opam
WORKDIR /home/opam
# Fresh opam root on the pinned opam-repository snapshot (the base image's root and switch
# came from an unpinned snapshot of its own build date, so they are not reused).
RUN curl -sfL -o /tmp/opam-repo.tgz \
      "https://github.com/ocaml/opam-repository/archive/${OPAM_REPO_COMMIT}.tar.gz" \
 && echo "${OPAM_REPO_SHA256}  /tmp/opam-repo.tgz" | sha256sum -c - \
 && mkdir /home/opam/opam-repository-pinned \
 && tar xzf /tmp/opam-repo.tgz -C /home/opam/opam-repository-pinned --strip-components=1 \
 && rm /tmp/opam-repo.tgz \
 && rm -rf /home/opam/.opam \
 && opam init --bare --disable-sandboxing --no-setup -y pinned /home/opam/opam-repository-pinned \
 && opam option --global 'archive-mirrors=["https://opam.ocaml.org/cache"]' \
 && opam option --global archive-mirrors \
 && opam switch create hdl --empty -y
# A local-path repository has no archive mirror, so one upstream HTTP 500 (stdlib-shims from
# GitHub, first build 2026-09-28) failed the whole install. Fall back to the official opam cache
# and retry downloads; opam still checks every archive against the pinned repository's checksums.
ENV OPAMRETRIES=5

# Install the OCaml toolchain. With a committed .locked file: install exactly that set and
# fail if a freshly generated lock differs (reproducibility check). Without one: solve,
# then publish the generated lock for the main session to commit.
COPY --chown=opam:opam lock/ /home/opam/protoemu-hdl/
RUN cd /home/opam/protoemu-hdl \
 && if [ -f protoemu-hdl.opam.locked ]; then \
      opam install -y --deps-only --locked ./protoemu-hdl.opam; \
    else \
      opam install -y --deps-only ./protoemu-hdl.opam; \
    fi \
 && mkdir -p /opt/protoemu/lock \
 && cp protoemu-hdl.opam /opt/protoemu/lock/ \
 && cd /opt/protoemu/lock && opam lock ./protoemu-hdl.opam \
 && if [ -f /home/opam/protoemu-hdl/protoemu-hdl.opam.locked ]; then \
      diff -u /home/opam/protoemu-hdl/protoemu-hdl.opam.locked /opt/protoemu/lock/protoemu-hdl.opam.locked; \
    fi \
 && opam switch export --freeze /opt/protoemu/lock/switch-export.txt \
 && opam list --installed --columns=name,version > /opt/protoemu/lock/opam-list.txt \
 && opam clean --download-cache --logs

ENV PROTOEMU_OCAML_VERSION=5.3.0 \
    PROTOEMU_OCS_DATE=${OSS_CAD_SUITE_DATE} \
    PROTOEMU_COCOTB_VERSION=${COCOTB_VERSION} \
    PROTOEMU_PYTEST_VERSION=${PYTEST_VERSION} \
    PROTOEMU_VERILATOR_MIN=${VERILATOR_MIN} \
    PROTOEMU_TT_IVERILOG_BIN=/opt/tt-iverilog/bin \
    PROTOEMU_TT_IVERILOG_VERSION=${TT_IVERILOG_VERSION} \
    OSS_CAD_SUITE=/opt/oss-cad-suite
# order matters: venv (cocotb 2.0.1, not the cocotb bundled in OSS CAD Suite), then the TT
# iverilog, then OSS CAD Suite, then the opam switch
ENV PATH=/opt/venv/bin:/opt/tt-iverilog/bin:/opt/oss-cad-suite/bin:/home/opam/.opam/hdl/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

COPY --chown=opam:opam selfcheck.sh /opt/protoemu/selfcheck.sh
COPY --chown=opam:opam selfcheck/ /opt/protoemu/selfcheck/
# the base image ENTRYPOINT (`opam exec --`) is kept
CMD ["bash"]
