/**
 * Every combination of the strategy builder's choices, run with the page's own
 * engine over the live picks, then compared with what luck alone produces.
 *
 *   npx vite-node scripts/search-strategies.ts <picks.json> [out.json]
 *
 * Returns are flat-stake ROI (profit per dollar bet, every selected fight bet,
 * no bankroll stop), so strategies of different lengths compare fairly.
 *
 * The luck baseline simulates whole seasons: each fight's winner is drawn from
 * the odds' vig-free chances, every strategy is re-scored on that season, and
 * the best and worst results are recorded. Strategies share fights, so this
 * keeps their overlap, which a per-strategy test would ignore.
 */
import { readFileSync, writeFileSync } from 'node:fs'
import {
  AXES, DEFAULT_STRATEGY, PRESETS, payout, runStrategy, type Cond, type Side, type Strategy,
} from '../src/utils/betting'
import type { BettingPick } from '../src/types/api'

const [, , inPath, outPath] = process.argv
const picks: BettingPick[] = JSON.parse(readFileSync(inPath, 'utf8')).picks
picks.sort((x, y) => x.event_date.localeCompare(y.event_date) || x.fight_id.localeCompare(y.fight_id))
const N_MIN = 50 // below this a return is not a finding
const SIMS = 1000

const TRAITS: Side[] = ['fav', 'dog', 'model', 'style', 'young', 'reach', 'tall', 'streak', 'fresh']
const CONDS: Cond[] = ['plus150', 'gap3', 'title', 'main', 'oppko', 'opprust', 'oppup', 'medown', 'oppdebut']
const CONV: [number, number][] = [[0, 60], [10, 60], [20, 60], [30, 60]]
const EDGE: [number, number][] = [[-30, 30], [5, 30], [10, 30], [-30, -5]]

function subsets<T>(xs: T[], max: number): T[][] {
  const out: T[][] = [[]]
  for (const x of xs) for (const s of out.slice()) if (s.length < max) out.push([...s, x])
  return out
}

// Every strategy, keyed by the exact set of bets it makes: two names for the
// same bets are one strategy.
const byBets = new Map<string, { name: string; idx: Int32Array; side: Uint8Array; odds: Float64Array }>()
let tried = 0
const index = new Map(picks.map((f, i) => [f.fight_id, i]))
for (const sides of subsets(TRAITS, 3)) {
  if (!sides.length || (sides.includes('fav') && sides.includes('dog'))) continue
  const axesOptions = sides.includes('style') ? AXES.map(([k]) => [k]) : [[]]
  for (const axes of axesOptions)
    for (const cond of subsets(CONDS, 2))
      for (const conv of CONV)
        for (const edge of EDGE) {
          const s: Strategy = { ...DEFAULT_STRATEGY, sides, axes, cond, conv, edge }
          tried++
          const bets = runStrategy(picks, s, { stake: 1, weightClass: '', since: '' })
          if (!bets.length) continue
          const key = bets.map((b) => `${b.f.fight_id}${b.a ? 'a' : 'b'}`).join(',')
          if (byBets.has(key)) continue
          const name = [
            sides.join('+') + (axes.length ? `(${axes[0]})` : ''),
            ...cond,
            conv[0] ? `conv${conv[0]}+` : '',
            edge[0] === -30 && edge[1] === 30 ? '' : edge[0] === -30 ? `edge<=${edge[1]}` : `edge${edge[0]}+`,
          ].filter(Boolean).join(' | ')
          byBets.set(key, {
            name,
            idx: Int32Array.from(bets.map((b) => index.get(b.f.fight_id)!)),
            side: Uint8Array.from(bets.map((b) => (b.a ? 1 : 0))),
            odds: Float64Array.from(bets.map((b) => b.odds)),
          })
        }
}
const all = [...byBets.values()]

const realWinA = Uint8Array.from(picks.map((f) => (f.a_won ? 1 : 0)))
const roiOf = (st: (typeof all)[number], winA: Uint8Array) => {
  let p = 0
  for (let i = 0; i < st.idx.length; i++) p += st.side[i] === winA[st.idx[i]] ? payout(st.odds[i]) : -1
  return p / st.idx.length
}
const real = all.map((st) => ({ name: st.name, n: st.idx.length, roi: roiOf(st, realWinA) }))
const big = real.map((r, i) => [r, all[i]] as const).filter(([r]) => r.n >= N_MIN)

// Luck: seeded so the run repeats exactly.
let seed = 20261202
const rand = () => {
  seed = (seed + 0x6d2b79f5) | 0
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}
const fairA = picks.map((f) => f.implied_prob_a / (f.implied_prob_a + f.implied_prob_b))
const pct = (xs: number[], q: number) => { const s = xs.slice().sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(q * s.length))] }
const presetKeys = new Set(PRESETS.map(([, s]) =>
  runStrategy(picks, s, { stake: 1, weightClass: '', since: '' }).map((b) => `${b.f.fight_id}${b.a ? 'a' : 'b'}`).join(',')))
const presetIdx = all.map((_, i) => i).filter((i) => presetKeys.has([...byBets.keys()][i]))
const simMax: number[] = [], simMin: number[] = [], simPos: number[] = [], simMedian: number[] = []
const winA = new Uint8Array(picks.length)
for (let k = 0; k < SIMS; k++) {
  for (let i = 0; i < picks.length; i++) winA[i] = rand() < fairA[i] ? 1 : 0
  const rois = big.map(([, st]) => roiOf(st, winA))
  simMax.push(Math.max(...rois)); simMin.push(Math.min(...rois))
  simPos.push(rois.filter((r) => r > 0).length / rois.length)
  simMedian.push(pct(rois, 0.5))
}

const rois = big.map(([r]) => r.roi)
const sorted = big.map(([r]) => r).sort((a, b) => b.roi - a.roi)
const realMax = sorted[0].roi, realMin = sorted.at(-1)!.roi
const report = {
  fights: picks.length,
  combinations_tried: tried,
  distinct_strategies: all.length,
  with_50_plus_bets: big.length,
  real: {
    best: sorted.slice(0, 15), worst: sorted.slice(-15).reverse(),
    percentiles: Object.fromEntries([0, 0.05, 0.25, 0.5, 0.75, 0.95, 1].map((q) => [q, pct(rois, q)])),
    share_positive: rois.filter((r) => r > 0).length / rois.length,
  },
  luck: {
    sims: SIMS,
    best_median: pct(simMax, 0.5), best_95: pct(simMax, 0.95),
    worst_median: pct(simMin, 0.5), worst_5: pct(simMin, 0.05),
    share_positive_median: pct(simPos, 0.5), share_positive_95: pct(simPos, 0.95),
    median_roi_median: pct(simMedian, 0.5),
    p_best_at_least_real: simMax.filter((m) => m >= realMax).length / SIMS,
    p_worst_at_most_real: simMin.filter((m) => m <= realMin).length / SIMS,
  },
  presets_distinct: presetIdx.length,
}
console.log(JSON.stringify(report, null, 1))
if (outPath) writeFileSync(outPath, JSON.stringify({ ...report, every: real }, null, 0))
