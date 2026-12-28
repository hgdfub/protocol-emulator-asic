# Tiny Tapeout precheck, mirroring tt-gds-action precheck/action.yml:
# ubuntu-24.04 + setup-python 3.11 + pip install precheck/requirements.txt + Nix (klayout, magic
# from the nixpkgs revision pinned in tt-support-tools precheck/default.nix), then
#   nix-shell --run "python precheck.py --gds <tt_submission gds> --tech ihp-sg13cmos5l"
ARG UBUNTU_IMAGE
ARG UV_IMAGE
FROM ${UV_IMAGE} AS uvsrc
FROM ${UBUNTU_IMAGE}

ARG PYTHON_VERSION
ARG TT_SUPPORT_TOOLS_REF
ARG PRECHECK_NIXPKGS_REV

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl xz-utils git jq sudo \
 && rm -rf /var/lib/apt/lists/*

COPY --from=uvsrc /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
RUN uv venv --python "${PYTHON_VERSION}" /opt/venv \
 && curl -sfL "https://raw.githubusercontent.com/TinyTapeout/tt-support-tools/${TT_SUPPORT_TOOLS_REF}/precheck/requirements.txt" -o /tmp/req.txt \
 && VIRTUAL_ENV=/opt/venv uv pip install --no-cache -r /tmp/req.txt && rm /tmp/req.txt

# single-user Nix for an unprivileged user (the installer refuses single-user mode as root);
# ubuntu:24.04 ships a default user "ubuntu" with uid 1000, remove it first
RUN userdel -r ubuntu && useradd -m -u 1000 tt && mkdir -m 0755 /nix && chown tt /nix
USER tt
ENV USER=tt HOME=/home/tt
RUN curl -sfL https://nixos.org/nix/install -o /tmp/nix-install && sh /tmp/nix-install --no-daemon && rm /tmp/nix-install
ENV PATH=/opt/venv/bin:/home/tt/.nix-profile/bin:$PATH NIX_PATH=nixpkgs=https://github.com/NixOS/nixpkgs/archive/${PRECHECK_NIXPKGS_REV}.tar.gz

# pre-build the precheck shell (klayout + magic) so runs do not download it again
RUN mkdir -p /home/tt/precheck-nix \
 && curl -sfL "https://raw.githubusercontent.com/TinyTapeout/tt-support-tools/${TT_SUPPORT_TOOLS_REF}/precheck/default.nix" -o /home/tt/precheck-nix/default.nix \
 && cd /home/tt/precheck-nix && nix-build --no-out-link \
 && nix-shell --run 'klayout -v; magic --version'
RUN git config --global --add safe.directory '*'
