# drand client image for offline BLS verification of quicknet beacons (W3 plan 定 4, W3-6b; drand receipt §7).
# Base: official node 24 LTS (bookworm-slim), pinned by the multi-arch index digest read from Docker Hub on
# 2026-11-14 18:45Z (tag 24-bookworm-slim). Build with
#   env/remote/bm-build.sh --context env/drand --tag protoemu-drand:<tag> --pull-base \
#     --base-image node:24-bookworm-slim@sha256:dc26ae92c9fb15cf6b1d63e20f0944b2efe0f115b20e00be48fb23fceb061c54 \
#     --expect-base-id <ID>
# Phase 1 (2026-11-14, image protoemu-drand:w3-lockgen) ran npm install and produced package-lock.json; its
# integrity for drand-client@1.4.2 equals the drand receipt line 246 (sha512-jeNJ...27NA==) and it is committed
# next to this file. This is phase 2: `npm ci` from the lockfile only. Runs with --network none: it reads saved
# beacon JSON and the pinned chain info, never the network.
FROM node:24-bookworm-slim@sha256:dc26ae92c9fb15cf6b1d63e20f0944b2efe0f115b20e00be48fb23fceb061c54
WORKDIR /opt/drand
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund \
 && node --version > /opt/drand/node-version.txt \
 && npm ls --all > /opt/drand/npm-ls.txt
USER node
