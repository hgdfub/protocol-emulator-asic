// Offline BLS verification of drand quicknet beacons for the RS-1 seed (W3 plan W3-6b; drand receipt §7, §8;
// design v1:471 as frozen at A1). Runs in the drand client image (protoemu-drand:w3: node 24, drand-client 1.4.2
// from env/drand/package-lock.json, under /opt/drand) with --network none: it reads saved JSON only.
//
//   node tools/drand/verify_bls.mjs --info INFO.json --round R BEACON.json [BEACON.json ...]
//
// INFO.json is a saved quicknet /info document; it must equal the pinned chain (hash, public key, period, genesis,
// scheme), because drand-client verifies with the public key of the chain info it is given and checks the pinned
// hash and key only in its HTTP client, which is not used here. Each BEACON.json must be the beacon of round R
// (R an integer >= 1: fetchBeacon treats 0 as "the latest round") and pass drand-client's checks: round,
// randomness = sha256(signature), BLS signature on G1 (RFC 9380 DST), and the signature in canonical compressed form
// (48 bytes, x < p; added 2026-11-16). One line per beacon, "OK file" or
// "FAIL file: reason". Exit 0 if every beacon passes, 1 if any fails or the info is not the pinned chain, 2 on a
// usage error (no beacon file, bad arguments).
import {createRequire} from 'node:module'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'

const require = createRequire(process.env.DRAND_MODULES || '/opt/drand/')
const {fetchBeacon} = require('drand-client')

// quicknet as pinned on 2026-09-29 (drand receipt §1; tools/drand/drand_seed.py QUICKNET)
export const QUICKNET = {
  hash: '52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971',
  public_key: '83cf0f2896adee7eb8b5f01fcad3912212c437e0073e911fb90022d3e760183c8c4b450b6a0a6c3ac6a5776a2d1064510d1fec758c921cc22b0e17e63aaf4bcb5ed66304de9cf809bd274ca73bab4af5a6e9c76a4bc09e76eae8991ef5ece45a',
  period: 3,
  genesis_time: 1692803367,
  schemeID: 'bls-unchained-g1-rfc9380',
}

// Every field of the pin that differs, as "field: got X, pinned Y"; empty if the info is the pinned chain.
export function checkPinned(info) {
  const problems = []
  for (const [k, v] of Object.entries(QUICKNET)) {
    if (!info || info[k] !== v) problems.push(`${k}: got ${info ? JSON.stringify(info[k]) : 'no info'}, pinned ${JSON.stringify(v)}`)
  }
  return problems
}

// BLS12-381 base field modulus. The signature must be the canonical 48-byte compressed encoding of its G1 point:
// drand-client also accepts the 96-byte uncompressed form and a compressed x >= p, and with the randomness
// recomputed as sha256 of those other bytes one signature would give several "valid" randomness values, so the seed
// would not be unique (found by the channel-2 calibration of 2026-11-16, docs/plans/w3-cal-ch2/bls/).
const BLS_P = 0x1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaabn

// null if `hex` is a canonical compressed G1 encoding (48 bytes, compression flag set, infinity flag clear, x < p),
// else the reason. Whether the point lies on the curve and in the subgroup is left to the BLS layer.
export function nonCanonical(hex) {
  if (typeof hex !== 'string' || !/^[0-9a-fA-F]{96}$/.test(hex)) return 'signature must be 48 bytes (96 hex digits), the compressed form'
  const b = Buffer.from(hex, 'hex')
  if ((b[0] & 0x80) === 0) return 'signature not canonical: compression flag clear'
  if ((b[0] & 0x40) !== 0) return 'signature not canonical: infinity flag set'
  b[0] &= 0x1f
  if (BigInt('0x' + b.toString('hex')) >= BLS_P) return 'signature not canonical: x >= p'
  return null
}

// {ok: true} if `beacon` is the valid beacon of `round` under `info`, else {ok: false, reason}.
// Uses drand-client's own verification through a ChainClient that serves only the given documents.
export async function verifyBeaconAt(info, beacon, round) {
  if (!Number.isInteger(round) || round < 1) return {ok: false, reason: `round must be an integer >= 1, got ${round}`}
  if (!beacon || typeof beacon !== 'object') return {ok: false, reason: 'no beacon'}
  const enc = nonCanonical(beacon.signature)
  if (enc) return {ok: false, reason: enc}
  const client = {
    options: {disableBeaconVerification: false, noCache: false},
    latest: async () => { throw new Error('latest() is not available offline') },
    get: async (r) => {
      if (r !== round) throw new Error(`asked for round ${r}, have ${round}`)
      return beacon
    },
    chain: () => ({baseUrl: 'offline:', info: async () => info}),
  }
  try {
    const b = await fetchBeacon(client, round)
    if (b.round !== round) return {ok: false, reason: `returned round ${b.round}, expected ${round}`}
    return {ok: true}
  } catch (e) {
    return {ok: false, reason: String(e && e.message ? e.message : e)}
  }
}

async function main(argv) {
  let infoPath = null, round = null
  const files = []
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--info') infoPath = argv[++i]
    else if (argv[i] === '--round') round = Number(argv[++i])
    else if (argv[i].startsWith('--')) { console.error(`verify_bls: unknown argument ${argv[i]}`); return 2 }
    else files.push(argv[i])
  }
  if (!infoPath || round === null || files.length === 0) {
    console.error('usage: verify_bls.mjs --info INFO.json --round R BEACON.json [BEACON.json ...]')
    return 2
  }
  const info = JSON.parse(readFileSync(infoPath, 'utf8'))
  const pin = checkPinned(info)
  if (pin.length) {
    console.log(`FAIL ${infoPath}: not the pinned quicknet chain: ${pin.join('; ')}`)
    return 1
  }
  let failed = 0
  for (const f of files) {
    let r
    try { r = await verifyBeaconAt(info, JSON.parse(readFileSync(f, 'utf8')), round) } catch (e) { r = {ok: false, reason: String(e.message || e)} }
    if (r.ok) console.log(`OK ${f} round ${round}`)
    else { console.log(`FAIL ${f}: ${r.reason}`); failed = 1 }
  }
  return failed
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main(process.argv.slice(2))
}
