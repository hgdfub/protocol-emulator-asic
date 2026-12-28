# Tier-D order: receipt (main session, 2026-12-22)



Rule: `docs/plans/w11/tierd/PLAN.md`, "Order" (the seed rule of the G-D draw, `docs/plans/w9/gd/draw/README.md`, used as a Fisher-Yates shuffle over the IN rows in their committed order).

| Item | Value |
|---|---|
| List commit C | `d4e742c99c2fcc3daef6acabae8301f08381746c` (CENSUS.tsv, DECISIONS.txt, CENSUS.md with main's rulings R1 and R2, PLAN.md addendum). `order.py list` at C: census_sha256 `246d61b9…e02d77`, in_list_sha256 `3dd3e044…c92587`, n = 6 |
| Ordering tool | `tools/census/order.py` with 28 vectors and 29 tests, committed at 3ed7236ac before the list was fixed; `git diff --stat 3ed7236ac C -- tools/census` is empty |
| Report | C alone on a line in main's reply to the owner; the tool call right after it: `date -u` 2026-12-22T13:18:03.116Z |
| T | rounded up: **2026-12-22T13:18:04Z = 1797945484** |
| r* | **35047394** (round time 1797945546 = 13:19:06Z, strictly later than T + 60 s = 13:19:04Z; `drand_seed.py round`) |
| The round did not exist yet | a fetch attempt at 13:18:31Z, made too early by mistake, was answered HTTP 425 "Too Early" by api.drand.sh and 404 by drand.cloudflare.com (`raw/fetch-early-20261222T131831Z.txt`) |
| Beacons | api.drand.sh and drand.cloudflare.com, fetched 13:19:28.253Z-13:19:28.765Z through hostguard, UA `drand-seed-fetch/1.0` (`raw/fetch-20261222.txt`); byte-identical, sha256 `7f3681c3b9730db55b78e8e36623e46c2db72019ee96bf1809ddfb66e316db3e` (`beacons.sha256`) |
| randomness | `5acef62ec77681c9a05c3050bb2a3970f3ec8336a06f25fe8a4e3252d5c782cf` |
| S | `0182254464ff7a360017e8c45ae2f1dc6a5b06f993351c6c78552bdeb01a58d9` (`derive.txt`, `drand_seed.py derive`, rc 0; recomputed with printf and sha256sum only: the same) |
| Order | `order.txt` (`order.py order`, rc 0): **1 em4305, 2 sdcard_sd, 3 t55xx, 4 iec, 5 swim, 6 am230x** |
| Batches | batch 1 = em4305, sdcard_sd, t55xx, iec; batch 2 = swim, am230x |
| BLS signature check | see "Signature check" at the end of this file |

## A report time that was not used

Right after the commit command printed C (13:16:24Z), main ran `date -u` (13:16:39.826Z) and computed a round from it (T = 1797945400, round 35047366). That was not a report: C had only been printed by the commit command, not stated in a reply to the owner. Main then stated C in a reply, and the T above is the time after that reply. The earlier candidate was dropped before any beacon had been requested: the first request of any round is the 13:18:31Z attempt above, for round 35047394. Round 35047366 was never fetched.

## What a reader can and cannot check

- Can: C contains the list and the rules' outcome per decoder; the tool and its vectors are older than C; S and the order follow from C and the public round 35047394 by the commands above; the round's signature (below).
- Cannot: that C existed before the round. The commit was not pushed anywhere before the draw, so the report time rests on this session's record and the local commit time, not on a third party.

## Files

`beacon-*-35047394.json`, `beacons.sha256`, `derive.txt`, `order.txt`, `bls-run.sh` (byte copy of `docs/plans/w9/gd/draw/bls-run.sh` except header lines 2 and 3), `neg/` (two negative controls: round 34108367's signature under round field 35047394; r*'s signature under round field 35047395), `raw/` (fetch logs, BLS console).

## Signature check (appended 2026-12-22, after the job returned)

Build machine, image protoemu-drand:w3 (ID `sha256:9759da4c45cb03d9e316285e61f52fcfdf53a8a2509e6a7f6be8e4e51c6c343f`, checked by bm-run), `--network none`, `tools/drand` and the pinned chain info as at C, `bls-run.sh`: both negative controls FAIL (rc 1 each), both beacons OK, `BLS RUN: PASS`, container rc 0 (`raw/tierd-bls-console.txt`). A first attempt never reached the container: the local client's 900 s wait allowance ran out while the job was queued (`raw/tierd-bls-attempt1-console.txt`, rc 124); it was resubmitted unchanged except for a longer allowance and `--memory 512m` (measured peak 21 MiB).
