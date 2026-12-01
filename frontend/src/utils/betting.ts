/**
 * The Betting Insights strategy engine: who a strategy backs in each fight,
 * what that bet paid, and the summaries the page shows.
 *
 * Everything runs over the settled live picks with pre-fight odds
 * (GET /analytics/betting-insights/picks). A strategy is a side to back plus
 * filters; a fight the side cannot decide (even odds, equal ages, an unranked
 * fighter) is skipped, never guessed.
 */
import { americanToPayout } from './odds'
import type { BettingPick } from '@t/api'

export type Side = 'fav' | 'dog' | 'model' | 'style' | 'young' | 'reach' | 'tall' | 'streak'
export type Cond = 'plus150' | 'onlyfav' | 'onlydog' | 'agree' | 'gap3' | 'title'
export type Range = [number, number]

export const SIDES: [Side, string][] = [
  ['fav', 'Vegas pick'], ['dog', 'Vegas underdog'], ['model', "Model's pick"], ['style', 'Style edge'],
  ['young', 'Younger fighter'], ['reach', 'Longer reach'], ['tall', 'Taller'], ['streak', 'Hotter streak'],
]

/** The fight page's style comparison axes, in its order. */
export const AXES: [string, string][] = [
  ['striking_offense', 'Striking offense'], ['striking_defense', 'Striking defense'],
  ['grappling_offense', 'Grappling offense'], ['grappling_defense', 'Grappling defense'],
  ['finishing', 'Finishing'], ['reach', 'Reach'], ['experience', 'Experience'],
]

export const CONDS: [Cond, string][] = [
  ['plus150', 'Odds +150 or longer'], ['onlyfav', 'Bet is the favorite'], ['onlydog', 'Bet is the underdog'],
  ['agree', 'Model agrees'], ['gap3', 'Age gap 3+ yrs'], ['title', 'Title fights'],
]

/** Slider bounds. The ends are open: the top means "and above", the bottom "and below". */
export const CONV: Range = [0, 60]
export const EDGE: Range = [-30, 30]
export const PCT: Range = [0, 100]
/** Top of "Lead by at least", in percentile points on each chosen skill. */
export const LEAD_MAX = 50

export interface Strategy {
  side: Side
  conv: Range
  edge: Range
  /** Style axis keys. With several, the backed fighter must lead on every one. */
  axes: string[]
  /** With two or more axes: the lead required on each, in percentile points. */
  lead: number
  /** With exactly one axis: the backed fighter's and the opponent's percentile ranges. */
  mine: Range
  opp: Range
  cond: Cond[]
}

const BASE: Strategy = { side: 'fav', conv: CONV, edge: EDGE, axes: [], lead: 0, mine: PCT, opp: PCT, cond: [] }

/** The ribbon and the All strategies table, in no particular order. */
export const PRESETS: [string, Strategy][] = (
  [
    ['Always the Vegas pick', { side: 'fav' }],
    ['Always the underdog', { side: 'dog' }],
    ["Model's pick", { side: 'model' }],
    ['Model, 20pp+ conviction', { side: 'model', conv: [20, 60] }],
    ['Model, 5-15pp edge over Vegas', { side: 'model', edge: [5, 15] }],
    ['Better striker', { side: 'style', axes: ['striking_offense'] }],
    ['Top-quarter striker vs bottom half', { side: 'style', axes: ['striking_offense'], mine: [75, 100], opp: [0, 50] }],
    ['Top-quarter wrestler vs bottom half', { side: 'style', axes: ['grappling_offense'], mine: [75, 100], opp: [0, 50] }],
    ['Top-quarter finisher vs bottom half', { side: 'style', axes: ['finishing'], mine: [75, 100], opp: [0, 50] }],
    ['Vegas pick with top-half striking defense', { side: 'fav', axes: ['striking_defense'], mine: [50, 100] }],
    ['Model when it disagrees with Vegas', { side: 'model', cond: ['onlydog'] }],
    ['Dog hunter (+150 or longer)', { side: 'dog', cond: ['plus150'] }],
    ['Youth movement (3+ yrs younger)', { side: 'young', cond: ['gap3'] }],
    ['Younger + model agrees', { side: 'young', cond: ['agree'] }],
    ['Younger fighter', { side: 'young' }],
    ['Longer reach', { side: 'reach' }],
    ['Taller', { side: 'tall' }],
    ['Hotter streak', { side: 'streak' }],
  ] as [string, Partial<Strategy>][]
).map(([name, s]) => [name, { ...BASE, ...s }])

/** Fewer bets than this and a return says little; the page flags it. */
export const SMALL_SAMPLE = 50

/** Whole dollars, "-$1,234"; with sign, gains read "+$1,234". */
export const money = (v: number, sign = false) =>
  (v < 0 ? '-' : sign && v > 0 ? '+' : '') + '$' + Math.abs(Math.round(v)).toLocaleString('en-US')

/** Profit per dollar as a signed percentage, "+4.2%". */
export const roiLabel = (roi: number) => `${roi >= 0 ? '+' : ''}${(roi * 100).toFixed(1)}%`

/** American odds with an explicit plus, "+150". */
export const oddsLabel = (o: number) => (o > 0 ? '+' : '') + o

/** Profit on a winning $1 at these American odds. */
export const payout = (odds: number) => americanToPayout(odds, 1)

/** Fighter A's percentile minus B's on an axis, or null when either is unranked. */
export function styleGapA(f: BettingPick, ax: string): number | null {
  const p = f.style?.[ax]
  return !p || p[0] == null || p[1] == null ? null : p[0] - p[1]
}

/** Fighter A's gap on every axis, or null when either fighter is unranked on one. */
function styleGaps(f: BettingPick, axes: string[]): number[] | null {
  const g = axes.map((ax) => styleGapA(f, ax))
  return g.some((x) => x == null) ? null : (g as number[])
}

/**
 * True when fighter A leads on every chosen axis (by more than the lead, with
 * two or more axes), false when B does, null when neither does or someone is
 * unranked. One axis needs only a lead of more than zero.
 */
export function styleAheadA(f: BettingPick, s: Pick<Strategy, 'axes' | 'lead'>): boolean | null {
  if (!s.axes.length) return null
  const g = styleGaps(f, s.axes)
  if (!g) return null
  const m = s.axes.length > 1 ? s.lead : 0
  if (g.every((x) => x > m)) return true
  if (g.every((x) => x < -m)) return false
  return null
}

/** Fights where both fighters are ranked on every one of these axes. */
export const rankedOnAll = (picks: BettingPick[], axes: string[]) =>
  axes.length ? picks.filter((f) => styleGaps(f, axes) != null).length : 0

/** True to back fighter A, false for B, null when the side cannot decide this fight. */
export function backsA(f: BettingPick, s: Strategy): boolean | null {
  const favA = f.odds_a < f.odds_b, even = f.odds_a === f.odds_b
  switch (s.side) {
    case 'model': return f.model_picked_a
    case 'style': return styleAheadA(f, s)
    case 'fav': return even ? null : favA
    case 'dog': return even ? null : !favA
    case 'young': return f.age_diff_years == null || f.age_diff_years === 0 ? null : f.age_diff_years < 0
    case 'reach': return !f.reach_diff_inches ? null : f.reach_diff_inches > 0
    case 'tall': return !f.height_diff_inches ? null : f.height_diff_inches > 0
    case 'streak': return !f.win_streak_diff ? null : f.win_streak_diff > 0
  }
}

const inRange = (v: number, [lo, hi]: Range, [min, max]: Range) =>
  (lo <= min || v >= lo - 1e-9) && (hi >= max || v <= hi + 1e-9)
const narrowed = ([lo, hi]: Range, [min, max]: Range) => lo > min || hi < max

export interface Bet {
  f: BettingPick
  /** Backed fighter A. */
  a: boolean
  /** American odds of the backed fighter. */
  odds: number
  win: boolean
  /** Profit or loss at the stake. */
  pl: number
  /** What betting the Vegas favorite in the same fight would have made (0 at even odds). */
  fav: number
}

export interface RunOptions {
  stake: number
  weightClass?: string
  /** ISO date; fights before it are left out. */
  since?: string | null
}

/** Every bet the strategy makes, oldest first. */
export function runStrategy(picks: BettingPick[], s: Strategy, { stake, weightClass, since }: RunOptions): Bet[] {
  const cond = new Set(s.cond)
  const out: Bet[] = []
  for (const f of picks) {
    if (since && f.event_date < since) continue
    if (weightClass && f.weight_class !== weightClass) continue
    const a = backsA(f, s)
    if (a == null) continue
    const odds = a ? f.odds_a : f.odds_b, other = a ? f.odds_b : f.odds_a
    if (narrowed(s.conv, CONV) && (f.conviction == null || !inRange(f.conviction * 100, s.conv, CONV))) continue
    if (narrowed(s.edge, EDGE)) {
      if (f.win_prob_a == null) continue
      const edge = ((a ? f.win_prob_a : 1 - f.win_prob_a) - (a ? f.implied_prob_a : f.implied_prob_b)) * 100
      if (!inRange(edge, s.edge, EDGE)) continue
    }
    if (s.axes.length > 1) {
      // Several skills: the backed fighter leads on every one (the style side already does).
      if (styleAheadA(f, s) !== a) continue
    } else if (s.axes.length === 1) {
      const p = f.style?.[s.axes[0]]
      if (!p || p[0] == null || p[1] == null) continue
      const me = a ? p[0] : p[1], them = a ? p[1] : p[0]
      if (me < s.mine[0] || me > s.mine[1] || them < s.opp[0] || them > s.opp[1]) continue
    }
    if (cond.has('plus150') && odds < 150) continue
    if (cond.has('onlyfav') && !(odds < other)) continue
    if (cond.has('onlydog') && !(odds > other)) continue
    if (cond.has('agree') && f.model_picked_a !== a) continue
    if (cond.has('gap3') && (f.age_diff_years == null || Math.abs(f.age_diff_years) < 3)) continue
    if (cond.has('title') && !f.is_title_fight) continue
    const win = a === f.a_won
    const favA = f.odds_a < f.odds_b
    const fav = f.odds_a === f.odds_b ? 0 : favA === f.a_won ? payout(favA ? f.odds_a : f.odds_b) : -1
    out.push({ f, a, odds, win, pl: (win ? payout(odds) : -1) * stake, fav: fav * stake })
  }
  return out
}

export interface Summary {
  bets: number
  wins: number
  profit: number
  /** Profit per dollar staked. */
  roi: number
}

export function summarize(bets: Bet[], stake: number): Summary {
  const profit = bets.reduce((s, b) => s + b.pl, 0)
  return { bets: bets.length, wins: bets.filter((b) => b.win).length, profit, roi: bets.length ? profit / (bets.length * stake) : 0 }
}

/** Every preset over every fight at $100 a bet, best return first. */
export function rankPresets(picks: BettingPick[]): ({ name: string; strategy: Strategy } & Summary)[] {
  return PRESETS.map(([name, strategy]) => ({ name, strategy, ...summarize(runStrategy(picks, strategy, { stake: 100 }), 100) }))
    .sort((a, b) => b.roi - a.roi)
}

export interface Stats extends Summary {
  /** The Vegas favorite's profit on the same fights. */
  favProfit: number
  biggestWin: number
  /** Deepest fall from a high point, as a negative number (0 if it never fell). */
  worstSkid: number
  /**
   * About two standard deviations of total profit from luck alone: if every
   * bet's result is drawn from the strategy's own spread, a profit inside this
   * range is not distinguishable from chance.
   */
  luck: number
}

export function strategyStats(bets: Bet[], stake: number, start: number): Stats {
  const sum = summarize(bets, stake)
  let peak = start, bal = start, worstSkid = 0
  for (const b of bets) { bal += b.pl; peak = Math.max(peak, bal); worstSkid = Math.min(worstSkid, bal - peak) }
  const n = bets.length, mean = n ? sum.profit / n : 0
  const sd = n > 1 ? Math.sqrt(bets.reduce((s, b) => s + (b.pl - mean) ** 2, 0) / (n - 1)) : 0
  return {
    ...sum,
    favProfit: bets.reduce((s, b) => s + b.fav, 0),
    biggestWin: bets.reduce((m, b) => Math.max(m, b.pl), 0),
    worstSkid,
    luck: 2 * sd * Math.sqrt(n),
  }
}

export interface CalBucket {
  label: string
  /** Mean predicted chance in the bucket. */
  expected: number
  /** Share that won. */
  actual: number
  fights: number
}

const BUCKETS: Range[] = [[0.5, 0.55], [0.55, 0.6], [0.6, 0.65], [0.65, 0.7], [0.7, 0.75], [0.75, 0.8], [0.8, 1.01]]

/** Groups (chance, won) points into 5-point buckets from 50%; empty buckets are left out. */
export function calibrate(points: { p: number; won: boolean }[]): CalBucket[] {
  return BUCKETS.flatMap(([lo, hi]) => {
    const g = points.filter((x) => x.p >= lo && x.p < hi)
    if (!g.length) return []
    return [{
      label: hi > 1 ? `${Math.round(lo * 100)}%+` : `${Math.round(lo * 100)}-${Math.round(hi * 100)}%`,
      expected: g.reduce((s, x) => s + x.p, 0) / g.length,
      actual: g.filter((x) => x.won).length / g.length,
      fights: g.length,
    }]
  })
}

/** The favorite's implied chance and whether the favorite won, for every fight with a favorite. */
export const vegasPoints = (picks: BettingPick[]) =>
  picks.filter((f) => f.odds_a !== f.odds_b).map((f) => {
    const a = f.odds_a < f.odds_b
    return { p: a ? f.implied_prob_a : f.implied_prob_b, won: a === f.a_won }
  })

/** The model's chance for its pick and whether its pick won. */
export const modelPoints = (picks: BettingPick[]) =>
  picks.filter((f) => f.win_prob_a != null && f.model_picked_a != null).map((f) => ({
    p: f.model_picked_a ? f.win_prob_a! : 1 - f.win_prob_a!,
    won: f.model_picked_a === f.a_won,
  }))

/** Underdogs who won, longest odds first, with the odds they won at. */
export function upsets(picks: BettingPick[]): { f: BettingPick; odds: number }[] {
  return picks
    .filter((f) => f.odds_a !== f.odds_b && f.odds_a < f.odds_b !== f.a_won)
    .map((f) => ({ f, odds: f.a_won ? f.odds_a : f.odds_b }))
    .sort((a, b) => b.odds - a.odds)
}
