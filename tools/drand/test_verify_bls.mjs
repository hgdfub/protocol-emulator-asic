// Tests for tools/drand/verify_bls.mjs (W3 plan W3-6b; drand receipt §7 step 5, §8). Run in the drand client image
// (protoemu-drand:w3, node 24, drand-client 1.4.2 under /opt/drand), with --network none, from the repo root:
//   node tools/drand/test_verify_bls.mjs
// Prints PASS/FAIL per case and exits non-zero if any case fails. The three red cases of the drand receipt
// (signature with one bit flipped; the default chain's public key; round r's signature presented as round r+1)
// are the author's minimum examples; the formal calibration with an independent author's bad beacons is
// channel 2's (W3-5, second batch).
import {readFileSync, writeFileSync, mkdtempSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {checkPinned, verifyBeaconAt} from './verify_bls.mjs'

const D = 'docs/plans/2026-09-29-drand/'
const load = (f) => JSON.parse(readFileSync(D + f, 'utf8'))
const INFO = load('info_api_52db9ba7.json')        // quicknet /info, 2026-09-29
const DEFAULT_INFO = load('info_api_8990e7a9.json') // default chain /info, 2026-09-29
const R1 = load('r1_api.drand.sh.json')
const R1_CF = load('r1_drand.cloudflare.com.json')
const R30M = load('r30000000_api.drand.sh.json')
const R30M_2 = load('r30000000_api2.drand.sh.json')
const sha = (hex) => createHash('sha256').update(Buffer.from(hex, 'hex')).digest('hex')
const flipBit = (hex, i) => { const b = Buffer.from(hex, 'hex'); b[i >> 3] ^= 1 << (i & 7); return b.toString('hex') }

let fail = 0
const check = (name, cond, detail = '') => { if (cond) console.log(`PASS ${name}`); else { console.log(`FAIL ${name} ${detail}`); fail = 1 } }
const ok = async (name, info, beacon, round) => { const r = await verifyBeaconAt(info, beacon, round); check(name, r.ok === true, JSON.stringify(r)) }
// a red case must be refused, and for the reason named (so that, e.g., a BLS case is not caught only by the round check)
const BLS = /not valid/, ROUNDCHK = /not valid|asked for round/, PRE = /round must be/, ANY = /./
const bad = async (name, info, beacon, round, why = ANY) => {
  const r = await verifyBeaconAt(info, beacon, round)
  check(name, r.ok === false && typeof r.reason === 'string' && why.test(r.reason), JSON.stringify(r))
  if (r.ok === false) console.log(`     reason: ${r.reason}`)
}

// green: real quicknet beacons, two endpoints each, the first round and a later one
await ok('g1 round 1 (api.drand.sh)', INFO, R1, 1)
await ok('g2 round 1 (cloudflare)', INFO, R1_CF, 1)
await ok('g3 round 30000000 (api.drand.sh)', INFO, R30M, 30000000)
await ok('g4 round 30000000 (api2)', INFO, R30M_2, 30000000)

// red: the drand receipt's three, plus the checks the client does before BLS
const sigFlip = flipBit(R30M.signature, 77)
await bad('r1a signature one bit flipped (randomness left as is)', INFO, {...R30M, signature: sigFlip}, 30000000)
// a flipped bit leaves no valid G1 point: the BLS layer refuses it while decoding the signature
await bad('r1b signature one bit flipped, randomness = sha256(new signature): BLS layer must reject', INFO,
  {...R30M, signature: sigFlip, randomness: sha(sigFlip)}, 30000000, /not in prime-order subgroup|bad point|not valid/)
// a valid G1 point that is the signature of another round: only the pairing check can refuse it
await bad('r1c valid signature point of round 1 presented as round 30000000: pairing must reject', INFO,
  {round: 30000000, signature: R1.signature, randomness: sha(R1.signature)}, 30000000, BLS)
await bad('r2 default chain public key with the quicknet scheme', {...INFO, public_key: DEFAULT_INFO.public_key}, R30M, 30000000, /not valid|length|point|hex|invalid/i)
await bad('r3 round r signature presented as round r+1', INFO, {...R30M, round: 30000001}, 30000001, BLS)
await bad('r4 beacon of round r when r+1 is asked', INFO, R30M, 30000001, ROUNDCHK)
await bad('r5 round 0 is refused (the 0 trap: the client would take the latest round)', INFO, R1, 0, PRE)
await bad('r6 randomness not sha256(signature)', INFO, {...R1, randomness: R30M.randomness}, 1)

// canonical encoding (added 2026-11-16 after the channel-2 calibration, docs/plans/w3-cal-ch2/bls/): the same G1
// point written another way must be refused, otherwise one signature yields several "valid" randomness values and
// the seed is not unique. The genuine signature of round 30000000 has x + p < 2^381, so x + p fits the 48 bytes.
const BLS_P = 0x1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaabn
const xPlusP = (hex) => {
  const b = Buffer.from(hex, 'hex'); const flags = b[0] & 0xe0; b[0] &= 0x1f
  const y = BigInt('0x' + b.toString('hex')) + BLS_P
  const out = Buffer.from(y.toString(16).padStart(96, '0'), 'hex'); out[0] |= flags
  return out.toString('hex')
}
const sigXP = xPlusP(R30M.signature)
check('e0 x + p construction fits 48 bytes', sigXP.length === 96 && sigXP !== R30M.signature)
await bad('e1 non-canonical encoding x + p of the genuine point, randomness recomputed', INFO,
  {...R30M, signature: sigXP, randomness: sha(sigXP)}, 30000000, /canonical/)
// the uncompressed form of the same point: x || y, 96 bytes, flags clear; y = sqrt(x^3 + 4) (p = 3 mod 4), the
// root picked by the compressed form's sort flag (set = the larger of y and p - y)
const modpow = (b, e, m) => { let r = 1n; b %= m; while (e > 0n) { if (e & 1n) r = r * b % m; b = b * b % m; e >>= 1n } return r }
const uncompressed = (hex) => {
  const b = Buffer.from(hex, 'hex'); const sort = (b[0] & 0x20) !== 0; b[0] &= 0x1f
  const x = BigInt('0x' + b.toString('hex'))
  let y = modpow((x * x * x + 4n) % BLS_P, (BLS_P + 1n) / 4n, BLS_P)
  if ((y > BLS_P - y) !== sort) y = BLS_P - y
  return x.toString(16).padStart(96, '0') + y.toString(16).padStart(96, '0')
}
const sig96 = uncompressed(R30M.signature)
check('e2a uncompressed construction is a curve point', sig96.length === 192)
await bad('e2 the uncompressed (96-byte) form of the genuine point, randomness recomputed', INFO,
  {...R30M, signature: sig96, randomness: sha(sig96)}, 30000000, /48 bytes/)

// pinned chain info
check('p1 quicknet info passes the pin', checkPinned(INFO).length === 0, JSON.stringify(checkPinned(INFO)))
check('p2 default chain info fails the pin', checkPinned(DEFAULT_INFO).length >= 3, JSON.stringify(checkPinned(DEFAULT_INFO)))
check('p3 public key changed fails the pin', checkPinned({...INFO, public_key: DEFAULT_INFO.public_key}).length === 1)
check('p4 period changed fails the pin', checkPinned({...INFO, period: 30}).length === 1)
check('p5 scheme changed fails the pin', checkPinned({...INFO, schemeID: 'pedersen-bls-unchained'}).length === 1)

// command line: exit codes and one line per beacon
const cli = (args) => spawnSync(process.execPath, ['tools/drand/verify_bls.mjs', ...args], {encoding: 'utf8'})
let c = cli(['--info', D + 'info_api_52db9ba7.json', '--round', '30000000', D + 'r30000000_api.drand.sh.json', D + 'r30000000_api2.drand.sh.json'])
check('c1 CLI two good beacons exit 0', c.status === 0 && (c.stdout.match(/^OK /mg) || []).length === 2, c.stdout + c.stderr)
c = cli(['--info', D + 'info_api_8990e7a9.json', '--round', '30000000', D + 'r30000000_api.drand.sh.json'])
check('c2 CLI default chain info exit 1', c.status === 1 && /FAIL/.test(c.stdout), c.stdout + c.stderr)
c = cli(['--info', D + 'info_api_52db9ba7.json', '--round', '30000001', D + 'r30000000_api.drand.sh.json'])
check('c3 CLI wrong round exit 1', c.status === 1 && /FAIL/.test(c.stdout), c.stdout + c.stderr)
c = cli(['--info', D + 'info_api_52db9ba7.json', '--round', '1'])
check('c4 CLI no beacon file exit 2', c.status === 2, c.stdout + c.stderr)
// only the pin can refuse this: the chain hash is not used by the signature check
const tmp = mkdtempSync(join(tmpdir(), 'vb-')), badHash = join(tmp, 'info_badhash.json')
writeFileSync(badHash, JSON.stringify({...INFO, hash: '00'.repeat(32)}))
c = cli(['--info', badHash, '--round', '30000000', D + 'r30000000_api.drand.sh.json'])
check('c5 CLI info with another chain hash exit 1 (pin)', c.status === 1 && /not the pinned quicknet chain/.test(c.stdout) && !/^OK /m.test(c.stdout), c.stdout + c.stderr)

console.log(fail ? 'SOME FAILED' : 'ALL PASS')
process.exit(fail)
