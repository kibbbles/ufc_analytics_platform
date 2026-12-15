/**
 * The Betting Insights strategy engine: who a strategy backs in each fight,
 * what that bet paid, and the summaries the page shows.
 *
 * Everything runs over the settled live picks with pre-fight odds
 * (GET /analytics/betting-insights/picks). A strategy is one or more traits of
 * the fighter to back plus filters; a fight where no one fighter has every
 * trait (even odds, equal ages, an unranked fighter, or the traits split
 * between the two) is skipped, never guessed.
 */
import { americanToPayout } from './odds'
import type { BettingPick } from '@t/api'

export type Side =
  | 'fav'
  | 'dog'
  | 'model'
  | 'style'
  | 'young'
  | 'reach'
  | 'tall'
  | 'streak'
  | 'fresh'
export type Cond = 'plus150' | 'gap3' | 'title' | Situation
export type Situation = 'main' | 'oppko' | 'opprust' | 'oppup' | 'medown' | 'oppdebut'
export type Range = [number, number]

/** Traits of the fighter to back. A strategy picks one or more; the same fighter must have all of them. */
export const SIDES: [Side, string][] = [
  ['fav', 'Vegas pick'],
  ['dog', 'Vegas underdog'],
  ['model', "Model's pick"],
  ['style', 'Style edge'],
  ['young', 'Younger'],
  ['reach', 'Longer reach'],
  ['tall', 'Taller'],
  ['streak', 'Hotter streak'],
  ['fresh', 'Fresher (shorter layoff)'],
]
export const sideLabel = (k: Side) => SIDES.find(x => x[0] === k)![1]

/** Traits no fighter can have together: picking one drops the other. */
const EXCLUSIVE: Partial<Record<Side, Side>> = { fav: 'dog', dog: 'fav' }

/** The traits after tapping k: off if on (unless it is the last one), on if off. */
export function toggleSide(sides: Side[], k: Side): Side[] {
  if (sides.includes(k)) return sides.length > 1 ? sides.filter(x => x !== k) : sides
  return [...sides.filter(x => x !== EXCLUSIVE[k]), k]
}

/** The fight page's style comparison axes, in its order. */
export const AXES: [string, string][] = [
  ['striking_offense', 'Striking offense'],
  ['striking_defense', 'Striking defense'],
  ['grappling_offense', 'Grappling offense'],
  ['grappling_defense', 'Grappling defense'],
  ['finishing', 'Finishing'],
  ['reach', 'Reach'],
  ['experience', 'Experience'],
]

export const CONDS: [Cond, string][] = [
  ['plus150', 'Odds +150 or longer'],
  ['gap3', 'Age gap 3+ yrs'],
  ['title', 'Title fights'],
]

/** Each fighter's situation coming in, seen from the fighter you back. */
export const SITUATIONS: [Situation, string][] = [
  ['main', 'Main event'],
  ['oppko', 'Opponent off a KO loss'],
  ['opprust', 'Opponent out 1 year+'],
  ['oppup', 'Opponent moving up'],
  ['medown', 'Your fighter moving down'],
  ['oppdebut', "Opponent's UFC debut"],
]
export const condLabel = (k: Cond) => [...CONDS, ...SITUATIONS].find(x => x[0] === k)![1]

/** Slider bounds. The ends are open: the top means "and above", the bottom "and below". */
export const CONV: Range = [0, 60]
export const EDGE: Range = [-30, 30]
export const PCT: Range = [0, 100]
/** Top of "Minimum lead on each skill", in percentile points. */
export const LEAD_MAX = 50

export interface Strategy {
  /** Traits of the fighter to back; at least one. */
  sides: Side[]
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

export const DEFAULT_STRATEGY: Strategy = {
  sides: ['fav'],
  conv: CONV,
  edge: EDGE,
  axes: [],
  lead: 0,
  mine: PCT,
  opp: PCT,
  cond: [],
}
const BASE = DEFAULT_STRATEGY

/** The stake a new visitor starts with: $1,000 covers every live fight at $50 even for the Vegas pick. */
export const DEFAULT_STAKE = 50
/** The starting bankroll, and so the most one bet can be. */
export const START = 1000

export interface Preset {
  /**
   * Stable across renames: links (?preset=) and saved choices use it. Never
   * reuse an id for a different strategy.
   */
  id: string
  name: string
  /** Short enough for a chip on a 375px phone, beside the other fighter's chip. */
  chip: string
  strategy: Strategy
}

/**
 * The ribbon and the Ranked strategies table, in no particular order. Chosen as
 * common ideas, not by their results: the ranking would otherwise be mostly luck.
 */
export const PRESETS: Preset[] = (
  [
    ['vegas-pick', 'Always the Vegas pick', 'Vegas pick', { sides: ['fav'] }],
    ['underdog', 'Always the underdog', 'Underdog', { sides: ['dog'] }],
    ['model-pick', "Model's pick", "Model's pick", { sides: ['model'] }],
    [
      'model-conviction-20',
      'Model, 20pp+ conviction',
      'Model 20pp+',
      { sides: ['model'], conv: [20, 60] },
    ],
    [
      'model-edge-5-15',
      'Model, 5-15pp edge over Vegas',
      'Edge 5-15pp',
      { sides: ['model'], edge: [5, 15] },
    ],
    [
      'better-striker',
      'Better striker',
      'Better striker',
      { sides: ['style'], axes: ['striking_offense'] },
    ],
    [
      'top-striker-vs-bottom-half',
      'Top-quarter striker vs bottom half',
      'Top striker',
      { sides: ['style'], axes: ['striking_offense'], mine: [75, 100], opp: [0, 50] },
    ],
    [
      'top-wrestler-vs-bottom-half',
      'Top-quarter wrestler vs bottom half',
      'Top wrestler',
      { sides: ['style'], axes: ['grappling_offense'], mine: [75, 100], opp: [0, 50] },
    ],
    [
      'top-finisher-vs-bottom-half',
      'Top-quarter finisher vs bottom half',
      'Top finisher',
      { sides: ['style'], axes: ['finishing'], mine: [75, 100], opp: [0, 50] },
    ],
    [
      'vegas-pick-striking-defense',
      'Vegas pick with top-half striking defense',
      'Vegas + defense',
      { sides: ['fav'], axes: ['striking_defense'], mine: [50, 100] },
    ],
    [
      'model-vs-vegas',
      'Model when it disagrees with Vegas',
      'Model vs Vegas',
      { sides: ['model', 'dog'] },
    ],
    [
      'dog-hunter',
      'Dog hunter (+150 or longer)',
      'Dog hunter',
      { sides: ['dog'], cond: ['plus150'] },
    ],
    [
      'youth-movement',
      'Youth movement (3+ yrs younger)',
      'Youth movement',
      { sides: ['young'], cond: ['gap3'] },
    ],
    ['younger-model', 'Younger + model agrees', 'Younger + model', { sides: ['young', 'model'] }],
    ['younger', 'Younger fighter', 'Younger', { sides: ['young'] }],
    ['longer-reach', 'Longer reach', 'Longer reach', { sides: ['reach'] }],
    ['taller', 'Taller', 'Taller', { sides: ['tall'] }],
    ['hotter-streak', 'Hotter streak', 'Hotter streak', { sides: ['streak'] }],
    [
      'younger-taller-longer-reach',
      'Younger, taller and longer reach',
      'Younger, taller, reach',
      { sides: ['young', 'tall', 'reach'] },
    ],
    ['fresher', 'Fresher fighter', 'Fresher', { sides: ['fresh'] }],
    [
      'vegas-pick-main-event',
      'Vegas pick in main events',
      'Vegas, main event',
      { sides: ['fav'], cond: ['main'] },
    ],
    [
      'underdog-main-event',
      'Underdog in main events',
      'Dog, main event',
      { sides: ['dog'], cond: ['main'] },
    ],
    [
      'vegas-pick-title',
      'Vegas pick in title fights',
      'Vegas, title',
      { sides: ['fav'], cond: ['title'] },
    ],
    [
      'underdog-title',
      'Underdog in title fights',
      'Dog, title',
      { sides: ['dog'], cond: ['title'] },
    ],
    [
      'vegas-pick-vs-ko-loss',
      'Vegas pick vs opponent off a KO loss',
      'Vegas vs KO loss',
      { sides: ['fav'], cond: ['oppko'] },
    ],
    [
      'underdog-vs-ko-loss',
      'Underdog vs opponent off a KO loss',
      'Dog vs KO loss',
      { sides: ['dog'], cond: ['oppko'] },
    ],
    [
      'vegas-pick-vs-layoff',
      'Vegas pick vs opponent out 1 year+',
      'Vegas vs layoff',
      { sides: ['fav'], cond: ['opprust'] },
    ],
    [
      'underdog-vs-layoff',
      'Underdog vs opponent out 1 year+',
      'Dog vs layoff',
      { sides: ['dog'], cond: ['opprust'] },
    ],
    [
      'vegas-pick-vs-moving-up',
      'Vegas pick vs opponent moving up',
      'Vegas vs moving up',
      { sides: ['fav'], cond: ['oppup'] },
    ],
    [
      'underdog-vs-moving-up',
      'Underdog vs opponent moving up',
      'Dog vs moving up',
      { sides: ['dog'], cond: ['oppup'] },
    ],
    [
      'vegas-pick-moving-down',
      'Vegas pick moving down',
      'Vegas moving down',
      { sides: ['fav'], cond: ['medown'] },
    ],
    [
      'underdog-moving-down',
      'Underdog moving down',
      'Dog moving down',
      { sides: ['dog'], cond: ['medown'] },
    ],
    [
      'vegas-pick-vs-debut',
      'Vegas pick vs UFC debut',
      'Vegas vs debut',
      { sides: ['fav'], cond: ['oppdebut'] },
    ],
    [
      'underdog-vs-debut',
      'Underdog vs UFC debut',
      'Dog vs debut',
      { sides: ['dog'], cond: ['oppdebut'] },
    ],
    [
      'model-pick-main-event',
      "Model's pick in main events",
      'Model, main event',
      { sides: ['model'], cond: ['main'] },
    ],
    [
      'model-conviction-10',
      'Model, 10pp+ conviction',
      'Model 10pp+',
      { sides: ['model'], conv: [10, 60] },
    ],
    [
      'model-conviction-30',
      'Model, 30pp+ conviction',
      'Model 30pp+',
      { sides: ['model'], conv: [30, 60] },
    ],
    [
      'model-underdog-plus150',
      "Model's underdog at +150 or longer",
      "Model's dog +150",
      { sides: ['model', 'dog'], cond: ['plus150'] },
    ],
    [
      'model-edge-5',
      'Model, 5pp+ edge over Vegas',
      'Edge 5pp+',
      { sides: ['model'], edge: [5, 30] },
    ],
    [
      'model-edge-10',
      'Model, 10pp+ edge over Vegas',
      'Edge 10pp+',
      { sides: ['model'], edge: [10, 30] },
    ],
    ['vegas-pick-model', 'Vegas pick + model agrees', 'Vegas + model', { sides: ['fav', 'model'] }],
    ['vegas-pick-younger', 'Vegas pick + younger', 'Vegas + younger', { sides: ['fav', 'young'] }],
    ['underdog-younger', 'Underdog + younger', 'Dog + younger', { sides: ['dog', 'young'] }],
    [
      'vegas-pick-longer-reach',
      'Vegas pick + longer reach',
      'Vegas + reach',
      { sides: ['fav', 'reach'] },
    ],
    [
      'underdog-longer-reach',
      'Underdog + longer reach',
      'Dog + reach',
      { sides: ['dog', 'reach'] },
    ],
    [
      'vegas-pick-hotter-streak',
      'Vegas pick + hotter streak',
      'Vegas + streak',
      { sides: ['fav', 'streak'] },
    ],
    [
      'underdog-hotter-streak',
      'Underdog + hotter streak',
      'Dog + streak',
      { sides: ['dog', 'streak'] },
    ],
    ['vegas-pick-fresher', 'Vegas pick + fresher', 'Vegas + fresher', { sides: ['fav', 'fresh'] }],
    [
      'better-wrestler',
      'Better wrestler',
      'Better wrestler',
      { sides: ['style'], axes: ['grappling_offense'] },
    ],
    [
      'better-finisher',
      'Better finisher',
      'Better finisher',
      { sides: ['style'], axes: ['finishing'] },
    ],
  ] as [string, string, string, Partial<Strategy>][]
).map(([id, name, chip, s]) => ({ id, name, chip, strategy: { ...BASE, ...s } }))

/** The preset with this id, if any. */
export const presetById = (id: string | null | undefined): Preset | undefined =>
  id ? PRESETS.find(p => p.id === id) : undefined

const ord = (n: number) =>
  n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][n % 10] ?? 'th'))

/** A conviction or edge range in words, "+5pp or more". */
export function rangeText([l, h]: Range, [min, max]: Range, signed: boolean) {
  const f = (v: number) => `${signed && v > 0 ? '+' : ''}${v}pp`
  if (l <= min && h >= max) return 'Any'
  if (l <= min) return `${f(h)} or less`
  if (h >= max) return `${f(l)} or more`
  return `${f(l)} to ${f(h)}`
}

/** A percentile range in words, "75th or higher". */
export function pctText([l, h]: Range) {
  if (l <= 0 && h >= 100) return 'Any'
  if (l <= 0) return `${ord(h)} or lower`
  if (h >= 100) return `${ord(l)} or higher`
  return `${ord(l)} to ${ord(h)}`
}

/** True when a slider covers its whole range, i.e. filters nothing. */
export const isFull = (r: Range, [min, max]: Range) => r[0] <= min && r[1] >= max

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
  const g = axes.map(ax => styleGapA(f, ax))
  return g.some(x => x == null) ? null : (g as number[])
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
  if (g.every(x => x > m)) return true
  if (g.every(x => x < -m)) return false
  return null
}

/** Fights where both fighters are ranked on every one of these axes. */
export const rankedOnAll = (picks: BettingPick[], axes: string[]) =>
  axes.length ? picks.filter(f => styleGaps(f, axes) != null).length : 0

/** True when fighter A has this trait, false when B does, null when it cannot decide this fight. */
export function traitA(
  f: BettingPick,
  side: Side,
  s: Pick<Strategy, 'axes' | 'lead'>,
): boolean | null {
  const favA = f.odds_a < f.odds_b,
    even = f.odds_a === f.odds_b
  switch (side) {
    case 'model':
      return f.model_picked_a
    case 'style':
      return styleAheadA(f, s)
    case 'fav':
      return even ? null : favA
    case 'dog':
      return even ? null : !favA
    case 'young':
      return f.age_diff_years == null || f.age_diff_years === 0 ? null : f.age_diff_years < 0
    case 'reach':
      return !f.reach_diff_inches ? null : f.reach_diff_inches > 0
    case 'tall':
      return !f.height_diff_inches ? null : f.height_diff_inches > 0
    case 'streak':
      return !f.win_streak_diff ? null : f.win_streak_diff > 0
    // A debut has no layoff to compare.
    case 'fresh':
      return f.layoff_days_a == null ||
        f.layoff_days_b == null ||
        f.layoff_days_a === f.layoff_days_b
        ? null
        : f.layoff_days_a < f.layoff_days_b
  }
}

/** True to back fighter A, false for B, null unless one fighter has every chosen trait. */
export function backsA(f: BettingPick, s: Strategy): boolean | null {
  let a: boolean | null = null
  for (const side of s.sides) {
    const x = traitA(f, side, s)
    if (x == null || (a != null && x !== a)) return null
    a = x
  }
  return a
}

/** Whether the backed fighter (A when a) is in this situation coming in. */
function inSituation(f: BettingPick, a: boolean, k: Situation): boolean {
  const opp = a ? 'b' : 'a',
    me = a ? 'a' : 'b'
  switch (k) {
    case 'main':
      return f.is_main_event
    case 'oppko':
      return f[`ko_loss_last_${opp}`]
    case 'opprust':
      return (f[`layoff_days_${opp}`] ?? 0) >= 365
    case 'oppup':
      return f[`weight_move_${opp}`] === 1
    case 'medown':
      return f[`weight_move_${me}`] === -1
    case 'oppdebut':
      return f[`ufc_debut_${opp}`]
  }
}
const SITUATION_KEYS = new Set<Cond>(SITUATIONS.map(x => x[0]))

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

/**
 * Whether the strategy bets this fight, before its result is known: true to
 * back fighter A, false for B, null for no bet. Every filter but the date and
 * weight class lives here, so a settled fight and an upcoming one are judged
 * by the same rules.
 */
export function placeBet(f: BettingPick, s: Strategy): boolean | null {
  const a = backsA(f, s)
  if (a == null) return null
  const odds = a ? f.odds_a : f.odds_b
  if (
    narrowed(s.conv, CONV) &&
    (f.conviction == null || !inRange(f.conviction * 100, s.conv, CONV))
  )
    return null
  if (narrowed(s.edge, EDGE)) {
    if (f.win_prob_a == null) return null
    const edge =
      ((a ? f.win_prob_a : 1 - f.win_prob_a) - (a ? f.implied_prob_a : f.implied_prob_b)) * 100
    if (!inRange(edge, s.edge, EDGE)) return null
  }
  if (s.axes.length > 1) {
    // Several skills: the backed fighter leads on every one (the style side already does).
    if (styleAheadA(f, s) !== a) return null
  } else if (s.axes.length === 1) {
    const p = f.style?.[s.axes[0]]
    if (!p || p[0] == null || p[1] == null) return null
    const me = a ? p[0] : p[1],
      them = a ? p[1] : p[0]
    if (me < s.mine[0] || me > s.mine[1] || them < s.opp[0] || them > s.opp[1]) return null
  }
  const cond = new Set(s.cond)
  if (cond.has('plus150') && odds < 150) return null
  if (s.cond.some(k => SITUATION_KEYS.has(k) && !inSituation(f, a, k as Situation))) return null
  if (cond.has('gap3') && (f.age_diff_years == null || Math.abs(f.age_diff_years) < 3)) return null
  if (cond.has('title') && !f.is_title_fight) return null
  return a
}

/** Every bet the strategy makes, oldest first. */
export function runStrategy(
  picks: BettingPick[],
  s: Strategy,
  { stake, weightClass, since }: RunOptions,
): Bet[] {
  const out: Bet[] = []
  for (const f of picks) {
    if (since && f.event_date < since) continue
    if (weightClass && f.weight_class !== weightClass) continue
    const a = placeBet(f, s)
    if (a == null) continue
    const odds = a ? f.odds_a : f.odds_b
    const win = a === f.a_won
    const favA = f.odds_a < f.odds_b
    const fav =
      f.odds_a === f.odds_b ? 0 : favA === f.a_won ? payout(favA ? f.odds_a : f.odds_b) : -1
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
  return {
    bets: bets.length,
    wins: bets.filter(b => b.win).length,
    profit,
    roi: bets.length ? profit / (bets.length * stake) : 0,
  }
}

/**
 * The bets a bankroll could actually place: once it is below the stake,
 * betting stops and the rest of the fights go unbet.
 */
export function affordable(bets: Bet[], stake: number, start = START): Bet[] {
  let bal = start
  for (let i = 0; i < bets.length; i++) {
    if (bal < stake) return bets.slice(0, i)
    bal += bets[i].pl
  }
  return bets
}

/**
 * The presets by return, best first, each with its rank on that list and the
 * luck figures the builder's verdict uses. Strategies with fewer than
 * SMALL_SAMPLE bets come after all the others, so a handful of lucky bets never
 * tops the list.
 */
export function rankPresets(picks: BettingPick[]): (Preset & Stats & { rank: number })[] {
  const small = (bets: number) => (bets < SMALL_SAMPLE ? 1 : 0)
  return PRESETS.map(p => ({
    ...p,
    ...strategyStats(
      affordable(runStrategy(picks, p.strategy, { stake: DEFAULT_STAKE }), DEFAULT_STAKE),
      DEFAULT_STAKE,
      START,
    ),
  }))
    .sort((a, b) => small(a.bets) - small(b.bets) || b.roi - a.roi)
    .map((r, i) => ({ ...r, rank: i + 1 }))
}

export type Ranked = ReturnType<typeof rankPresets>[number]

/** Columns the Ranked strategies table sorts by. Record sorts by win rate, not by wins. */
export type BoardSort = 'bets' | 'record' | 'profit' | 'return'
export type SortDir = 'asc' | 'desc'
export const BOARD_SORTS: BoardSort[] = ['bets', 'record', 'profit', 'return']
/** What the table opens on, and what a link without a sort shows. */
export const BOARD_DEFAULT: { by: BoardSort; dir: SortDir } = { by: 'return', dir: 'desc' }

/**
 * The sort from the URL: ?sort=record&dir=asc. A link with neither opens on
 * the default, best return first; anything unknown falls back to it too.
 */
export function readBoardSort(params: URLSearchParams): { by: BoardSort; dir: SortDir } {
  const by = BOARD_SORTS.find(k => k === params.get('sort'))
  if (!by) return BOARD_DEFAULT
  return { by, dir: params.get('dir') === 'asc' ? 'asc' : 'desc' }
}

const boardValue = (r: Summary, by: BoardSort): number | null => {
  if (by === 'bets') return r.bets
  if (by === 'profit') return r.profit
  // A strategy with no bets has no win rate or return, rather than 0.
  if (!r.bets) return null
  return by === 'record' ? r.wins / r.bets : r.roi
}

/**
 * The ranked presets sorted by one column. Strategies with SMALL_SAMPLE+ bets
 * come first and the rest after them, each group sorted the same way, so a few
 * lucky bets never sort above a real sample. Ties go to the better return,
 * then the name; a strategy with no win rate or return goes last either way.
 */
export function sortBoard<T extends Summary & { name: string }>(
  rows: T[],
  by: BoardSort,
  dir: SortDir,
): T[] {
  const sign = dir === 'desc' ? -1 : 1
  const small = (r: T) => (r.bets < SMALL_SAMPLE ? 1 : 0)
  return [...rows].sort((a, b) => {
    if (small(a) !== small(b)) return small(a) - small(b)
    const x = boardValue(a, by),
      y = boardValue(b, by)
    if (x == null || y == null) {
      if (x != null || y != null) return x == null ? 1 : -1
    } else if (x !== y) return sign * (x - y)
    return b.roi - a.roi || a.name.localeCompare(b.name)
  })
}

/** A small seeded generator (mulberry32), so the band is the same on every render. */
function seeded(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/**
 * The 90% confidence interval for the bankroll after each bet: settle these
 * exact bets at random, each winning as often as its odds imply with the
 * bookmaker's margin taken out, many times over, and keep the middle 90% of
 * bankrolls at every step. A simulated bettor also stops once broke. Returns
 * [low, high], each with one value per bet plus the start.
 */
export function confidenceBand(
  bets: Bet[],
  stake: number,
  start = START,
  runs = 1000,
): [number[], number[]] {
  const rnd = seeded(20261202)
  const n = bets.length
  const p = bets.map(b => {
    const fairA = b.f.implied_prob_a / (b.f.implied_prob_a + b.f.implied_prob_b)
    return b.a ? fairA : 1 - fairA
  })
  const win = bets.map(b => payout(b.odds) * stake)
  const cols = Array.from({ length: n + 1 }, () => new Float64Array(runs))
  for (let k = 0; k < runs; k++) {
    let bal = start
    cols[0][k] = bal
    for (let i = 0; i < n; i++) {
      if (bal >= stake) bal += rnd() < p[i] ? win[i] : -stake
      cols[i + 1][k] = bal
    }
  }
  const lo: number[] = [],
    hi: number[] = []
  for (const c of cols) {
    c.sort()
    lo.push(c[Math.floor(runs * 0.05)])
    hi.push(c[Math.ceil(runs * 0.95) - 1])
  }
  return [lo, hi]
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

/** True when a profit (or loss) is bigger than luck alone usually makes it. */
export const beyondLuck = (profit: number, luck: number) => Math.abs(profit) > luck

/**
 * The builder's verdict on a profit, after "so ". Crossing the luck line is not
 * proof: the board ranks every preset, and at this line (about two standard
 * deviations) a couple of 50 are expected to cross it by chance alone.
 */
export function luckVerdict(profit: number, luck: number): string {
  return beyondLuck(profit, luck)
    ? `this is bigger than normal luck, though with ${PRESETS.length} strategies a couple are expected to cross that line by chance.`
    : 'this could still be luck.'
}

export function strategyStats(bets: Bet[], stake: number, start: number): Stats {
  const sum = summarize(bets, stake)
  let peak = start,
    bal = start,
    worstSkid = 0
  for (const b of bets) {
    bal += b.pl
    peak = Math.max(peak, bal)
    worstSkid = Math.min(worstSkid, bal - peak)
  }
  const n = bets.length,
    mean = n ? sum.profit / n : 0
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

const BUCKETS: Range[] = [
  [0.5, 0.55],
  [0.55, 0.6],
  [0.6, 0.65],
  [0.65, 0.7],
  [0.7, 0.75],
  [0.75, 0.8],
  [0.8, 1.01],
]

/** Groups (chance, won) points into 5-point buckets from 50%; empty buckets are left out. */
export function calibrate(points: { p: number; won: boolean }[]): CalBucket[] {
  return BUCKETS.flatMap(([lo, hi]) => {
    const g = points.filter(x => x.p >= lo && x.p < hi)
    if (!g.length) return []
    return [
      {
        label:
          hi > 1 ? `${Math.round(lo * 100)}%+` : `${Math.round(lo * 100)}-${Math.round(hi * 100)}%`,
        expected: g.reduce((s, x) => s + x.p, 0) / g.length,
        actual: g.filter(x => x.won).length / g.length,
        fights: g.length,
      },
    ]
  })
}

/** The favorite's implied chance and whether the favorite won, for every fight with a favorite. */
export const vegasPoints = (picks: BettingPick[]) =>
  picks
    .filter(f => f.odds_a !== f.odds_b)
    .map(f => {
      const a = f.odds_a < f.odds_b
      return { p: a ? f.implied_prob_a : f.implied_prob_b, won: a === f.a_won }
    })

/** The model's chance for its pick and whether its pick won. */
export const modelPoints = (picks: BettingPick[]) =>
  picks
    .filter(f => f.win_prob_a != null && f.model_picked_a != null)
    .map(f => ({
      p: f.model_picked_a ? f.win_prob_a! : 1 - f.win_prob_a!,
      won: f.model_picked_a === f.a_won,
    }))

/** Underdogs who won, longest odds first, with the odds they won at. */
export function upsets(picks: BettingPick[]): { f: BettingPick; odds: number }[] {
  return picks
    .filter(f => f.odds_a !== f.odds_b && f.odds_a < f.odds_b !== f.a_won)
    .map(f => ({ f, odds: f.a_won ? f.odds_a : f.odds_b }))
    .sort((a, b) => b.odds - a.odds)
}
